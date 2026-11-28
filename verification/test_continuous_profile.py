import math
import re
import unittest
from types import SimpleNamespace
import cfrp_router_cam as cam
from test_v105_selection_split import config

class ContinuousProfileTests(unittest.TestCase):
    def test_closed_profiles_feed_down_without_intermediate_rapid(self):
        for origin in ('Top','Bottom'):
            for arcs in (False,True):
                for role in ('inner','outer'):
                    with self.subTest(origin=origin,arcs=arcs,role=role):
                        pts=[(20+8*math.cos(i*math.pi/60),20+8*math.sin(i*math.pi/60)) for i in range(120)]
                        c=cam.Contour(pts,True,role=role)
                        cfg=dict(config(),stock=6.,extra=.3,full_depth=False,passes=3,lead=1.,z_origin=origin,arc_fit_enabled=arcs,tab_count=3,tab_flat=2.,tab_ramp=.4)
                        code=cam.generate_gcode([c],cfg)
                        self.assertEqual(code.count('(Closed profile: continue next depth'),2)
                        phase=code.split('(Phase:')[1]
                        lines=phase.splitlines()
                        downs=[i for i,l in enumerate(lines) if re.match(r'G1 Z.* F150$',l)]
                        self.assertEqual(len(downs),3)
                        self.assertFalse(any(l.startswith('G0') for l in lines[downs[0]+1:downs[-1]]))
                        moves=cam.parse_gcode_moves(code)
                        target=-6.3 if origin=='Top' else -.3
                        self.assertAlmostEqual(min(m.end[2] for m in moves),target)
                        self.assertEqual(sum(not m.rapid and m.start[:2]==m.end[:2] and m.end[2]<m.start[2]-.01 for m in moves),3)

    def test_open_paths_still_retract_and_single_pass_unchanged(self):
        c=cam.Contour([(0,0),(15,0)],False)
        cfg=dict(config(),full_depth=False,passes=2,stock=6.)
        code=cam.generate_gcode([c],cfg)
        self.assertNotIn('Closed profile: continue',code)
        phase=code.split('(Phase:')[1]
        self.assertGreaterEqual(phase.count('G0 Z'),4)
        circle=cam.Contour([(0,0),(10,0),(10,10),(0,10)],True,role='outer')
        self.assertNotIn('Closed profile: continue',cam.generate_gcode([circle],dict(cfg,passes=1)))

class FlatTabTests(unittest.TestCase):
    def profile(self, start=4., ramp=0., origin="Bottom", arcs=False):
        contour=cam.Contour([(10.,10.),(70.,10.),(70.,25.),(10.,25.)],
                            True,role="outer",tabs=[20.],start_s=start)
        cfg=dict(config(),stock=2.,extra=.3,z_origin=origin,lead=0.,
                 tab_count=1,tab_flat=3.,tab_remain=.5,tab_ramp=ramp,arc_fit_enabled=arcs)
        code=cam.generate_gcode([contour],cfg)
        return code,cfg,cam.parse_gcode_moves(code.split("(Phase:",1)[1].split("\nM",1)[0])

    def test_flat_tab_has_vertical_transitions_and_exact_crest_length(self):
        for origin,tab_z,cut_z in (("Top",-1.5,-2.3),("Bottom",.5,-.3)):
            for arcs in (False,True):
                for start in (4.,20.,18.5,21.5):
                    with self.subTest(origin=origin,arc_fit=arcs,start=start):
                        code,cfg,moves=self.profile(start=start,origin=origin,arcs=arcs)
                        xy=[m for m in moves if not m.rapid and m.start[:2]!=m.end[:2]]
                        self.assertTrue(all(m.start[2]==m.end[2] for m in xy))
                        crest=sum(math.dist(m.start[:2],m.end[:2]) for m in xy if m.end[2]==tab_z)
                        self.assertAlmostEqual(crest,3.,places=4)
                        steps=[m for m in moves if not m.rapid and {m.start[2],m.end[2]}=={cut_z,tab_z}]
                        self.assertEqual(len(steps),2)
                        self.assertTrue(all(m.start[:2]==m.end[:2] for m in steps))
                        for z in (tab_z,cut_z):
                            self.assertIn(f"G1 Z{cam.fmt(z)} F{cam.fmt(cfg['plunge'])}",code.splitlines())

    def test_flat_crest_remains_visible_and_positive_ramp_stays_diagonal(self):
        _,cfg,flat=self.profile()
        marked=cam.Toolpath3D.collect_tab_move_indices(SimpleNamespace(cfg=cfg,moves=flat))
        self.assertTrue(any(flat[i].start[2]==flat[i].end[2]==.5 for i in marked))
        _,_,ramp=self.profile(ramp=.35)
        sloped=[m for m in ramp if not m.rapid and m.start[:2]!=m.end[:2] and m.start[2]!=m.end[2]]
        self.assertEqual(len(sloped),2)
        self.assertTrue(all(abs(math.dist(m.start[:2],m.end[:2])-.35)<.0002 for m in sloped))


if __name__=='__main__':unittest.main()
