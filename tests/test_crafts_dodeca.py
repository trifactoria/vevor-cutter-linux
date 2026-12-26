"""Dodecahedron net: 12 faces, edges that match when folded, one tab per
glued edge on alternate outline edges, nothing overlapping."""

import math
import unittest

from crafts_fixtures import HAVE_IMAGING

from crafts import dodecanet as dn


class Solid(unittest.TestCase):
    def test_dodecahedron(self):
        v, faces, normals = dn.solid()
        self.assertEqual(len(v), 20)
        self.assertEqual(len(faces), 12)
        adj = dn.adjacency(faces)
        self.assertEqual(len(adj), 30)
        self.assertTrue(all(len(fs) == 2 for fs in adj.values()))
        for f in faces:
            for a, b in dn.face_edges(f):
                self.assertAlmostEqual(math.dist(v[a], v[b]), 1.0)
        for f, n in zip(faces, normals):          # counter-clockwise from outside
            a, b, c = (v[i] for i in f[:3])
            cr = dn._cross(dn._sub(b, a), dn._sub(c, a))
            self.assertGreater(dn._dot(cr, n), 0)


class NetTests(unittest.TestCase):
    def setUp(self):
        self.net = dn.Net(1.1)

    def test_twelve_faces_and_eleven_folds(self):
        self.assertEqual(len(self.net.pos), 12)
        self.assertEqual(len(self.net.fold_edges()), 11)

    def test_faces_keep_their_shape(self):
        v = self.net.verts
        for f, face in enumerate(self.net.faces):
            for a in face:
                for b in face:
                    self.assertAlmostEqual(math.dist(self.net.pos[f][a], self.net.pos[f][b]),
                                           1.1 * math.dist(v[a], v[b]), places=9)

    def test_fold_edges_join_their_faces(self):
        for c, (p, e) in self.net.parent.items():
            for i in e:
                self.assertLess(math.dist(self.net.pos[c][i], self.net.pos[p][i]), 1e-9)

    def test_outline_edges_pair_up(self):
        ol = self.net.outline()
        self.assertEqual(len(ol), 38)
        pairs = self.net.glue_pairs()
        self.assertEqual(len(pairs), 19)
        for e, ks in pairs.items():
            self.assertEqual(len(ks), 2)
            (f1, e1, p1, q1), (f2, e2, p2, q2) = ol[ks[0]], ol[ks[1]]
            self.assertNotEqual(f1, f2)
            self.assertEqual(set(e1), set(e2))
            self.assertEqual(e1, tuple(reversed(e2)))       # opposite directions: they meet when folded
            self.assertAlmostEqual(math.dist(p1, q1), math.dist(p2, q2))
        # every 3D edge is a fold or a glued pair
        self.assertEqual(len(pairs) + len(self.net.fold_edges()), 30)

    def test_one_tab_per_pair_on_alternate_edges(self):
        tabs = set(self.net.tabs())
        self.assertEqual(len(tabs), 19)
        for ks in self.net.glue_pairs().values():
            self.assertEqual(sum(1 for k in ks if k in tabs), 1)
        self.assertEqual(len({k % 2 for k in tabs}), 1)       # every other edge round the outline

    def test_nothing_overlaps(self):
        self.assertEqual(dn.overlaps(self.net, 0.25 / 1.1 * 1.1), [])

    def test_up_points_to_the_top_face(self):
        for f in range(12):
            u = self.net.up_dir(f)
            self.assertAlmostEqual(math.hypot(*u), 1.0)
        # a face next to the top: up points from its centre towards the shared edge
        top = self.net.top
        for c, (p, e) in self.net.parent.items():
            if p != top:
                continue
            a, b = sorted(e)
            mid = [(self.net.pos[c][a][i] + self.net.pos[c][b][i]) / 2 for i in range(2)]
            cen = self.net.centroid(c)
            to_edge = (mid[0] - cen[0], mid[1] - cen[1])
            u = self.net.up_dir(c)
            cosang = (u[0] * to_edge[0] + u[1] * to_edge[1]) / math.hypot(*to_edge)
            self.assertGreater(cosang, 0.99)


@unittest.skipUnless(HAVE_IMAGING, "needs Pillow, numpy and OpenCV")
class Placement(unittest.TestCase):
    def test_fits_page_and_clears_marks(self):
        from crafts import dodeca
        from crafts.common import MARKS_IN
        from crafts.images import ImageSet
        page, sheet, net, names = dodeca.render(ImageSet.synthetic_set(), dpi=100)
        self.assertEqual(sorted(names.values()).count("star"), 1)
        self.assertEqual(len(names), 12)
        outline = [c for c in sheet.cuts if c[2] == "ornament-outline"][0][0]
        self.assertEqual(len([c for c in sheet.cuts if c[2] == "hanging-slot"]), 1)
        for x, y in outline:
            self.assertTrue(0.3 <= x <= 8.2 and 0.3 <= y <= 9.98, (x, y))
            for mx, my in MARKS_IN:
                self.assertGreater(math.dist((x, y), (mx, my)), 0.4)
        self.assertEqual(sum(1 for f in sheet.folds if f[1] == "mountain"), 11 + 19)


if __name__ == "__main__":
    unittest.main()
