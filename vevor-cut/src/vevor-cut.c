#include <libusb-1.0/libusb.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define VID 0x0483
#define PID 0x5750
#define IFACE 0
#define EP_OUT 0x02

#define TIMEOUT_MS 120000
#define CHUNK_SIZE 16
#define CHUNK_SLEEP_US 10000

static int flag_force = 0;
static int flag_verbose = 0;

static const char *PRELUDE =
    "PU;\r\n"
    "PU0,0;\r\n"
    "PU;\r\n"
    "IN;\r\n"
    "PA;\r\n"
    "PU;\r\n";

static const char *TRAILER =
    "\r\nPU;\r\n"
    "PA;\r\n"
    "PU0,0;\r\n"
    "PU;\r\n"
    "PU0,0;\r\n"
    "PU;\r\n";

static void usage(void) {
    fprintf(stderr,
        "Usage:\n"
        "  vevor-cut file.hpgl\n"
        "  vevor-cut --test\n"
        "  vevor-cut --dry-run file.hpgl\n"
        "  vevor-cut --debug file.hpgl\n"
        "  vevor-cut --fix file.hpgl [output.hpgl]\n"
        "  vevor-cut --info\n"
        "  vevor-cut --force file.hpgl\n"
        "  vevor-cut --verbose file.hpgl\n"
    );
}

static int ask(const char *msg) {
    char buf[16];
    if (flag_force) return 1;
    fprintf(stderr, "\nWARNING: %s\nContinue? (y/N): ", msg);
    fflush(stderr);
    if (!fgets(buf, sizeof(buf), stdin)) return 0;
    return buf[0] == 'y' || buf[0] == 'Y';
}

static char *read_file(const char *path, size_t *len_out) {
    FILE *f = fopen(path, "rb");
    if (!f) { perror("open"); return NULL; }

    if (fseek(f, 0, SEEK_END) != 0) { perror("fseek"); fclose(f); return NULL; }
    long file_len = ftell(f);
    if (file_len < 0) { perror("ftell"); fclose(f); return NULL; }
    rewind(f);

    if (file_len <= 0) {
        fprintf(stderr, "Empty HPGL file\n");
        fclose(f);
        return NULL;
    }

    char *buf = calloc(1, (size_t)file_len + 1);
    if (!buf) { perror("calloc"); fclose(f); return NULL; }

    size_t got = fread(buf, 1, (size_t)file_len, f);
    fclose(f);

    if (got != (size_t)file_len) {
        fprintf(stderr, "Read error: expected %ld bytes, got %zu\n", file_len, got);
        free(buf);
        return NULL;
    }

    *len_out = got;
    return buf;
}

static int has_tail_origin(const char *s, size_t n) {
    size_t start = n > 800 ? n - 800 : 0;
    return strstr(s + start, "PU0,0;") || strstr(s + start, "PU 0,0;");
}

static int sane_hpgl(const char *s) {
    return strstr(s, "PU") && strstr(s, "PD");
}

static int starts_with_prelude(const char *s, size_t n) {
    size_t p = strlen(PRELUDE);
    return n >= p && memcmp(s, PRELUDE, p) == 0;
}

static int ends_with_trailer(const char *s, size_t n) {
    size_t t = strlen(TRAILER);
    return n >= t && memcmp(s + n - t, TRAILER, t) == 0;
}

static void default_fixed_name(const char *input, char *out, size_t out_size) {
    const char *suffix = ".hpgl";
    size_t len = strlen(input);
    size_t suffix_len = strlen(suffix);

    if (len > suffix_len && strcmp(input + len - suffix_len, suffix) == 0) {
        snprintf(out, out_size, "%.*s-fixed.hpgl", (int)(len - suffix_len), input);
    } else {
        snprintf(out, out_size, "%s-fixed.hpgl", input);
    }
}

static int validate_hpgl(const char *hpgl, size_t hpgl_len) {
    if (strncmp(hpgl, "IN;", 3) != 0 && !starts_with_prelude(hpgl, hpgl_len)) {
        if (!ask("HPGL does not start with IN; or the vevor-cut safe prelude.")) return 0;
    }

    if (!sane_hpgl(hpgl)) {
        if (!ask("HPGL does not contain both PU and PD commands.")) return 0;
    }

    if (!has_tail_origin(hpgl, hpgl_len) && !ends_with_trailer(hpgl, hpgl_len)) {
        if (!ask("No PU0,0; near end. I will append safe return-to-origin trailer.")) return 0;
    }

    return 1;
}

static size_t trim_ws_right(const char *s, size_t n) {
    while (n > 0 && (s[n-1] == '\r' || s[n-1] == '\n' || s[n-1] == ' ' || s[n-1] == '\t')) {
        n--;
    }
    return n;
}

static int ends_with_cmd(const char *s, size_t n, const char *cmd) {
    n = trim_ws_right(s, n);
    size_t cmd_len = strlen(cmd);
    return n >= cmd_len && memcmp(s + n - cmd_len, cmd, cmd_len) == 0;
}

static size_t strip_trailing_reset_commands(const char *s, size_t n) {
    n = trim_ws_right(s, n);

    while (1) {
        if (ends_with_cmd(s, n, "IN;")) {
            n = trim_ws_right(s, n) - 3;
            n = trim_ws_right(s, n);
            continue;
        }

        if (ends_with_cmd(s, n, "SP0;")) {
            n = trim_ws_right(s, n) - 4;
            n = trim_ws_right(s, n);
            continue;
        }

        break;
    }

    return n;
}

static char *build_payload(
    const char *input,
    size_t input_len,
    size_t *out_len,
    int *added_pre,
    int *added_trailer
) {
    size_t clean_input_len = strip_trailing_reset_commands(input, input_len);

    *added_pre = !starts_with_prelude(input, clean_input_len);
    *added_trailer = !ends_with_trailer(input, clean_input_len);

    if (clean_input_len != input_len) {
        fprintf(stderr, "Removed %zu trailing reset/control bytes before appending trailer.\n",
                input_len - clean_input_len);
    }

    size_t total = clean_input_len;
    size_t pre_len = strlen(PRELUDE);
    size_t trailer_len = strlen(TRAILER);

    if (*added_pre) total += pre_len;
    if (*added_trailer) total += trailer_len;

    char *out = calloc(1, total + 1);
    if (!out) { perror("calloc"); return NULL; }

    size_t pos = 0;

    if (*added_pre) {
        memcpy(out + pos, PRELUDE, pre_len);
        pos += pre_len;
    }

    memcpy(out + pos, input, clean_input_len);
    pos += clean_input_len;

    if (*added_trailer) {
        memcpy(out + pos, TRAILER, trailer_len);
        pos += trailer_len;
    }

    *out_len = pos;
    return out;
}

static void print_commands(const char *label, const char *s, size_t n, char marker) {
    fprintf(stderr, "\n%s\n", label);

    size_t start = 0;
    for (size_t i = 0; i < n; i++) {
        if (s[i] == ';') {
            fprintf(stderr, "%c ", marker);
            fwrite(s + start, 1, i - start + 1, stderr);
            fprintf(stderr, "\n");

            start = i + 1;
            while (start < n && (s[start] == '\r' || s[start] == '\n' || s[start] == ' ' || s[start] == '\t')) {
                start++;
            }
            i = start > 0 ? start - 1 : 0;
        }
    }
}

static int write_file(const char *path, const char *data, size_t len) {
    FILE *f = fopen(path, "wb");
    if (!f) { perror("write"); return 1; }

    size_t wrote = fwrite(data, 1, len, f);
    fclose(f);

    if (wrote != len) {
        fprintf(stderr, "Write error: expected %zu bytes, wrote %zu\n", len, wrote);
        return 1;
    }

    fprintf(stderr, "Wrote fixed HPGL: %s (%zu bytes)\n", path, len);
    return 0;
}

static void print_usb_string(libusb_device_handle *h, uint8_t index, const char *label) {
    unsigned char buf[256];

    if (!h || index == 0) {
        fprintf(stderr, "%s: unavailable\n", label);
        return;
    }

    int r = libusb_get_string_descriptor_ascii(h, index, buf, sizeof(buf));
    if (r < 0) {
        fprintf(stderr, "%s: unavailable (%s)\n", label, libusb_error_name(r));
        return;
    }

    fprintf(stderr, "%s: %s\n", label, buf);
}

static void print_kernel_driver_status(libusb_device_handle *h, int iface) {
    if (!h) {
        fprintf(stderr, "Kernel driver attached: unknown (device could not be opened)\n");
        return;
    }

    int active = libusb_kernel_driver_active(h, iface);
    if (active == 1) {
        fprintf(stderr, "Kernel driver attached: yes, probably usblp\n");
    } else if (active == 0) {
        fprintf(stderr, "Kernel driver attached: no\n");
    } else {
        fprintf(stderr, "Kernel driver attached: unknown (%s)\n", libusb_error_name(active));
    }
}

static int kernel_driver_state(libusb_device_handle *h, int iface) {
    if (!h) return -999;
    return libusb_kernel_driver_active(h, iface);
}

static int find_bulk_out_endpoint(
    const struct libusb_interface_descriptor *iface_desc,
    uint8_t *ep_out
) {
    for (int i = 0; i < iface_desc->bNumEndpoints; i++) {
        const struct libusb_endpoint_descriptor *ep = &iface_desc->endpoint[i];
        int direction = ep->bEndpointAddress & LIBUSB_ENDPOINT_DIR_MASK;
        int transfer_type = ep->bmAttributes & LIBUSB_TRANSFER_TYPE_MASK;

        if (direction == LIBUSB_ENDPOINT_OUT && transfer_type == LIBUSB_TRANSFER_TYPE_BULK) {
            *ep_out = ep->bEndpointAddress;
            return 1;
        }
    }

    return 0;
}

static int find_interface(
    libusb_device *dev,
    int want_class,
    int want_iface,
    uint8_t *config_value,
    uint8_t *iface_number,
    uint8_t *ep_out
) {
    struct libusb_device_descriptor desc;
    int r = libusb_get_device_descriptor(dev, &desc);
    if (r != 0) return 0;

    /* Check every configuration/alternate setting so --info can help with
       devices that are visible but not configured exactly like the SK720T. */
    for (uint8_t c = 0; c < desc.bNumConfigurations; c++) {
        struct libusb_config_descriptor *config = NULL;
        r = libusb_get_config_descriptor(dev, c, &config);
        if (r != 0) continue;

        for (int i = 0; i < config->bNumInterfaces; i++) {
            const struct libusb_interface *iface = &config->interface[i];

            for (int a = 0; a < iface->num_altsetting; a++) {
                const struct libusb_interface_descriptor *iface_desc = &iface->altsetting[a];

                if (want_iface >= 0 && iface_desc->bInterfaceNumber != want_iface) continue;
                if (want_class >= 0 && iface_desc->bInterfaceClass != want_class) continue;

                if (find_bulk_out_endpoint(iface_desc, ep_out)) {
                    *config_value = config->bConfigurationValue;
                    *iface_number = iface_desc->bInterfaceNumber;
                    libusb_free_config_descriptor(config);
                    return 1;
                }
            }
        }

        libusb_free_config_descriptor(config);
    }

    return 0;
}

static void print_device_identity(
    libusb_device *dev,
    libusb_device_handle *h,
    const struct libusb_device_descriptor *desc
) {
    fprintf(stderr, "VID:PID: %04x:%04x\n", desc->idVendor, desc->idProduct);
    fprintf(stderr, "Bus: %u\n", libusb_get_bus_number(dev));
    fprintf(stderr, "Address: %u\n", libusb_get_device_address(dev));
    print_usb_string(h, desc->iManufacturer, "Manufacturer");
    print_usb_string(h, desc->iProduct, "Product");
}

static void print_supported_device(libusb_device *dev) {
    struct libusb_device_descriptor desc;
    libusb_device_handle *h = NULL;
    uint8_t config_value = 0;
    uint8_t iface_number = IFACE;
    uint8_t ep_out = EP_OUT;

    int r = libusb_get_device_descriptor(dev, &desc);
    if (r != 0) {
        fprintf(stderr, "Could not read device descriptor: %s\n", libusb_error_name(r));
        return;
    }

    r = libusb_open(dev, &h);

    fprintf(stderr, "\nKnown supported cutter:\n");
    fprintf(stderr, "Status: supported/tested VEVOR SK720T USB ID\n");
    print_device_identity(dev, h, &desc);

    if (r != 0) {
        fprintf(stderr, "Open status: failed (%s)\n", libusb_error_name(r));
    } else {
        fprintf(stderr, "Open status: ok\n");
    }

    if (find_interface(dev, -1, IFACE, &config_value, &iface_number, &ep_out)) {
        fprintf(stderr, "Configuration: %u\n", config_value);
        fprintf(stderr, "Interface: %u\n", iface_number);
        fprintf(stderr, "Detected bulk OUT endpoint: 0x%02x\n", ep_out);
    } else {
        fprintf(stderr, "Configuration: not found\n");
        fprintf(stderr, "Interface: %d not found with a bulk OUT endpoint\n", IFACE);
        fprintf(stderr, "Detected bulk OUT endpoint: not found\n");
    }

    print_kernel_driver_status(h, iface_number);

    int kdriver = kernel_driver_state(h, iface_number);
    if (r == 0 && config_value != 0 && iface_number == IFACE && ep_out == EP_OUT && kdriver == 0) {
        fprintf(stderr, "Ready for libusb sending: yes\n");
    } else if (r == 0 && config_value != 0 && iface_number == IFACE && ep_out == EP_OUT && kdriver == 1) {
        fprintf(stderr, "Ready for libusb sending: yes, after detaching the kernel driver\n");
    } else if (r != 0) {
        fprintf(stderr, "Ready for libusb sending: no, device could not be opened\n");
    } else if (config_value != 0 && iface_number == IFACE && ep_out == EP_OUT) {
        fprintf(stderr, "Ready for libusb sending: unknown, kernel driver status unavailable\n");
    } else {
        fprintf(stderr, "Ready for libusb sending: no, expected interface/endpoint not found\n");
    }

    if (h) libusb_close(h);
}

static int print_likely_device(libusb_device *dev, int *printed_header) {
    struct libusb_device_descriptor desc;
    libusb_device_handle *h = NULL;
    uint8_t config_value = 0;
    uint8_t iface_number = 0;
    uint8_t ep_out = 0;

    int r = libusb_get_device_descriptor(dev, &desc);
    if (r != 0) return 0;

    if (!find_interface(dev, LIBUSB_CLASS_PRINTER, -1, &config_value, &iface_number, &ep_out)) {
        return 0;
    }

    if (!*printed_header) {
        fprintf(stderr, "\nLikely USB printer/cutter devices:\n");
        *printed_header = 1;
    }

    r = libusb_open(dev, &h);

    fprintf(stderr, "\n");
    print_device_identity(dev, h, &desc);
    if (r != 0) {
        fprintf(stderr, "Open status: failed (%s)\n", libusb_error_name(r));
    } else {
        fprintf(stderr, "Open status: ok\n");
    }
    fprintf(stderr, "Configuration: %u\n", config_value);
    fprintf(stderr, "Interface: %u\n", iface_number);
    fprintf(stderr, "Bulk OUT endpoint: 0x%02x\n", ep_out);
    print_kernel_driver_status(h, iface_number);

    if (h) libusb_close(h);
    return 1;
}

static int info_usb(void) {
    libusb_context *ctx = NULL;
    libusb_device **devices = NULL;
    int found_supported = 0;
    int likely_count = 0;
    int printed_likely_header = 0;

    int r = libusb_init(&ctx);
    if (r != 0) {
        fprintf(stderr, "libusb_init failed: %s\n", libusb_error_name(r));
        return 1;
    }

    fprintf(stderr, "vevor-cut USB device scan\n");
    fprintf(stderr, "Known supported USB ID: %04x:%04x\n", VID, PID);

    ssize_t count = libusb_get_device_list(ctx, &devices);
    if (count < 0) {
        fprintf(stderr, "Could not list USB devices: %s\n", libusb_error_name((int)count));
        libusb_exit(ctx);
        return 1;
    }

    for (ssize_t i = 0; i < count; i++) {
        struct libusb_device_descriptor desc;
        r = libusb_get_device_descriptor(devices[i], &desc);
        if (r != 0) continue;

        if (desc.idVendor == VID && desc.idProduct == PID) {
            found_supported = 1;
            print_supported_device(devices[i]);
        }
    }

    for (ssize_t i = 0; i < count; i++) {
        if (print_likely_device(devices[i], &printed_likely_header)) {
            likely_count++;
        }
    }

    if (!found_supported && likely_count > 0) {
        fprintf(stderr,
            "\nNo known supported cutter was found.\n"
            "\n"
            "However, these USB printer-class devices may be compatible.\n"
            "If your cutter appears here, open an issue and include this output plus `lsusb -v`.\n"
        );
    } else if (!found_supported && likely_count == 0) {
        fprintf(stderr,
            "\nNo supported or likely compatible USB cutter devices found.\n"
            "Make sure the cutter is powered on and connected directly by USB.\n"
        );
    }

    libusb_free_device_list(devices, 1);
    libusb_exit(ctx);
    return 0;
}

static int send_usb(const unsigned char *data, size_t len) {
    libusb_context *ctx = NULL;
    libusb_device_handle *handle = NULL;

    int r = libusb_init(&ctx);
    if (r != 0) {
        fprintf(stderr, "libusb_init failed: %s\n", libusb_error_name(r));
        return 1;
    }

    handle = libusb_open_device_with_vid_pid(ctx, VID, PID);
    if (!handle) {
        fprintf(stderr, "Vevor cutter not found: %04x:%04x\n", VID, PID);
        libusb_exit(ctx);
        return 1;
    }

    if (libusb_kernel_driver_active(handle, IFACE) == 1) {
        fprintf(stderr, "Detaching Linux usblp driver...\n");
        libusb_detach_kernel_driver(handle, IFACE);
    }

    libusb_set_configuration(handle, 1);

    r = libusb_claim_interface(handle, IFACE);
    if (r != 0) {
        fprintf(stderr, "Could not claim USB interface: %s\n", libusb_error_name(r));
        fprintf(stderr, "Try fixing udev permissions or running with sudo.\n");
        libusb_close(handle);
        libusb_exit(ctx);
        return 1;
    }

    libusb_clear_halt(handle, EP_OUT);

    fprintf(stderr, "Sending %zu bytes...\n", len);

    for (size_t i = 0; i < len; i += CHUNK_SIZE) {
        int sent = 0;
        int chunk_len = (len - i > CHUNK_SIZE) ? CHUNK_SIZE : (int)(len - i);

        if (flag_verbose) {
            fwrite(data + i, 1, chunk_len, stderr);
        }

        r = libusb_bulk_transfer(
            handle,
            EP_OUT,
            (unsigned char *)data + i,
            chunk_len,
            &sent,
            TIMEOUT_MS
        );

        if (r != 0 || sent != chunk_len) {
            fprintf(stderr,
                "\nUSB write failed at byte %zu: %s, sent=%d/%d\n",
                i,
                libusb_error_name(r),
                sent,
                chunk_len
            );

            libusb_release_interface(handle, IFACE);
            libusb_close(handle);
            libusb_exit(ctx);
            return 1;
        }

        usleep(CHUNK_SLEEP_US);
    }

    usleep(1000000);
    libusb_clear_halt(handle, EP_OUT);

    libusb_release_interface(handle, IFACE);
    libusb_close(handle);
    libusb_exit(ctx);

    fprintf(stderr, "Done.\n");
    return 0;
}

int main(int argc, char **argv) {
    int mode_test = 0;
    int mode_dry = 0;
    int mode_debug = 0;
    int mode_fix = 0;
    int mode_info = 0;

    const char *file = NULL;
    const char *fix_out = NULL;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--force") == 0) flag_force = 1;
        else if (strcmp(argv[i], "--verbose") == 0) flag_verbose = 1;
        else if (strcmp(argv[i], "--dry-run") == 0) mode_dry = 1;
        else if (strcmp(argv[i], "--debug") == 0) mode_debug = 1;
        else if (strcmp(argv[i], "--fix") == 0) mode_fix = 1;
        else if (strcmp(argv[i], "--info") == 0) mode_info = 1;
        else if (strcmp(argv[i], "--test") == 0) mode_test = 1;
        else if (!file) file = argv[i];
        else fix_out = argv[i];
    }

    if (mode_info) {
        return info_usb();
    }

    if (mode_test) {
        const char *test_hpgl =
            "PU;\r\n"
            "PU0,0;\r\n"
            "PU;\r\n"
            "IN;\r\n"
            "PA;\r\n"
            "PU;\r\n"
            "PU0,0;\r\n"
            "PU;\r\n"
            "PD254,0;\r\n"
            "PD254,254;\r\n"
            "PD0,254;\r\n"
            "PD0,0;\r\n"
            "PU;\r\n"
            "PU0,0;\r\n"
            "PU;\r\n"
            "SP0;\r\n"
            "PU;\r\n";

        fprintf(stderr, "Test mode: 1/4 inch square at origin.\n");
        return send_usb((const unsigned char *)test_hpgl, strlen(test_hpgl));
    }

    if (!file) {
        usage();
        return 1;
    }

    size_t hpgl_len = 0;
    char *hpgl = read_file(file, &hpgl_len);
    if (!hpgl) return 1;

    if (!validate_hpgl(hpgl, hpgl_len)) {
        free(hpgl);
        return 1;
    }

    size_t payload_len = 0;
    int added_pre = 0;
    int added_trailer = 0;
    char *payload = build_payload(hpgl, hpgl_len, &payload_len, &added_pre, &added_trailer);
    if (!payload) {
        free(hpgl);
        return 1;
    }

    if (mode_debug) {
        if (added_pre) {
            print_commands("+++ ADDED STARTUP COMMANDS", PRELUDE, strlen(PRELUDE), '+');
        } else {
            fprintf(stderr, "\n=== STARTUP COMMANDS ALREADY PRESENT\n");
        }

        print_commands("--- ORIGINAL HPGL", hpgl, hpgl_len, ' ');

        if (added_trailer) {
            print_commands("+++ ADDED END COMMANDS", TRAILER, strlen(TRAILER), '+');
        } else {
            fprintf(stderr, "\n=== END COMMANDS ALREADY PRESENT\n");
        }

        fprintf(stderr, "\nFinal payload size: %zu bytes\n", payload_len);
        free(hpgl);
        free(payload);
        return 0;
    }

    if (mode_fix) {
        char default_out[4096];

        if (!fix_out) {
            default_fixed_name(file, default_out, sizeof(default_out));
            fix_out = default_out;
        }

        int rc = write_file(fix_out, payload, payload_len);
        free(hpgl);
        free(payload);
        return rc;
    }

    if (mode_dry) {
        fprintf(stderr, "Dry run OK. Would send %zu bytes.\n", payload_len);
        free(hpgl);
        free(payload);
        return 0;
    }

    int rc = send_usb((const unsigned char *)payload, payload_len);

    free(hpgl);
    free(payload);
    return rc;
}
