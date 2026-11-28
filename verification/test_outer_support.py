import copy,re,unittest
from shapely.geometry import Polygon,LineString
import cfrp_router_cam as cam
from test_pocket_compensation import cfg

def rect(x,y,w,h,name):
 return cam.Contour([(x,y),(x+w,y),(x+w,y+h),(x,y+h)],role='outer',forced_role='outer',object_name=name)
def settings(**kw):
 d=cfg(sheet_w=100.,sheet_h=100.,tool_d=2.,stock=2.,extra=.2,lead=1.,tab_count=0,tool_change_enabled=False,tool_wear_enabled=False,outer_safe_strategy=True,inner_size_adjust=0.,outer_size_adjust=0.);d.update(kw);return d
class OuterSupportTests(unittest.TestCase):
 def test_center_before_edge_overrides_manual(self):
  edge=rect(80,80,12,12,'EDGE');center=rect(42,42,12,12,'CENTER');edge.outer_cut_order=1
  self.assertEqual([c.object_name for c in cam.planned_contours([edge,center],settings())],['CENTER','EDGE'])
 def test_u_cavity_guest_before_host(self):
  host=cam.Contour([(60,20),(90,20),(90,90),(20,90),(20,20),(30,20),(30,80),(80,80),(80,30),(60,30)],role='outer',forced_role='outer',object_name='U')
  guest=rect(40,10,20,60,'GUEST')
  result,relations=cam.support_outer_sequence([host,guest],settings())
  self.assertIs(result[0],guest);self.assertTrue(any(a is guest and b is host for a,b,_ in relations))
 def test_right_side_start_lead_outside_and_exit_same(self):
  c=rect(70,30,20,40,'RIGHT');s=settings();route=cam.compensated_route(c,2,cfg=s)[0]
  r=cam.outer_start_route(c,route,s,[c],2);self.assertGreater(r[0][0],90)
  plan=cam.checked_outer_lead(c,r,s,[c],2);self.assertGreater(plan.entry[0],90)
  code=cam.generate_gcode([c],s);moves=cam.parse_gcode_moves(code)
  cuts=[m for m in moves if not m.rapid and m.start[:2]!=m.end[:2]]
  self.assertAlmostEqual(cuts[0].start[0],cuts[-1].end[0],places=3)
  self.assertAlmostEqual(cuts[0].start[1],cuts[-1].end[1],places=3)
 def test_no_clearance_rejected(self):
  c=rect(30,30,10,10,'C');host=rect(20,20,40,40,'HOST');s=settings();route=cam.compensated_route(c,2,cfg=s)[0]
  with self.assertRaises(ValueError):cam.outer_start_route(c,route,s,[c,host],2)
 def test_support_loss_without_enclosure(self):
  inner=rect(10,10,80,80,'BOUNDARY');inner.role='inner';inner.forced_role='inner'
  c=rect(40,40,10,10,'GUEST')
  risks=cam.support_disconnect_warnings([inner,c],settings())
  self.assertTrue(any(a is c and b is inner for a,b,_ in risks))
 def test_settings_disabled_preserves_legacy(self):
  a=rect(5,5,10,10,'A');b=rect(40,40,10,10,'B');a.outer_cut_order=1
  s=settings(outer_safe_strategy=False)
  self.assertIs(cam.planned_contours([a,b],s)[0],a)
 def test_start_avoids_existing_tab(self):
  c=rect(70,30,20,40,'R');c.tabs=[40.];s=settings(tab_count=1)
  route=cam.compensated_route(c,2,cfg=s)[0];r=cam.outer_start_route(c,route,s,[c],2)
  self.assertGreater(cam.dist(r[0],cam.point_at(c.points,40.,True)[0]),4.)
 def test_both_directions_and_finish_stages(self):
  for climb in (True,False):
   for finish in (False,True):
    c=rect(70,30,20,40,'R');s=settings(climb=climb,wall_finish=finish,onion_skin_enabled=finish)
    code=cam.generate_gcode([c],s)
    self.assertTrue(cam.parse_gcode_moves(code))
 def test_shallow_outer_keeps_its_original_phase(self):
  shallow=rect(5,5,10,10,'SHALLOW');shallow.target_depth=1.
  center=rect(40,40,10,10,'CENTER');edge=rect(80,80,10,10,'EDGE')
  seq,_=cam.support_outer_sequence([shallow,edge,center],settings())
  self.assertEqual([c.object_name for c in seq],['SHALLOW','CENTER','EDGE'])
 def test_tab_start_gap_follows_both_cut_directions(self):
  for climb in (True,False):
   c=rect(70,30,20,40,'R');c.tabs=[40.];s=settings(climb=climb,tab_count=1)
   route=cam._gcode_route_worker((1,c,s,2.,.2,2.))[2]
   r=cam.outer_start_route(c,route,s,[c],2)
   tab=cam.nearest_path_distance(r,cam.point_at(c.points,40.,True)[0],True)[1]
   self.assertAlmostEqual(tab-s['tab_flat']/2-s['tab_ramp'],5.,places=6)
   code=cam.generate_gcode([c],s)
   self.assertIn('tabs=1',code)
 def test_manual_start_retained_in_automatic_mode(self):
  c=rect(70,30,20,40,'R');c.tabs=[40.];c.start_s=10.;s=settings(tab_count=1)
  route=cam._gcode_route_worker((1,c,s,2.,.2,2.))[2]
  expected=cam.point_at(route,cam.nearest_path_distance(route,cam.point_at(c.points,10.,True)[0],True)[1],True)[0]
  self.assertEqual(cam.outer_start_route(c,route,s,[c],2)[0],expected)
 def test_cleared_tabs_do_not_change_start(self):
  c=rect(70,30,20,40,'R');c.tabs=[40.];c.tabs_cleared=True;s=settings(tab_count=1)
  route=cam._gcode_route_worker((1,c,s,2.,.2,2.))[2]
  r=cam.outer_start_route(c,route,s,[c],2);c.tabs=[]
  self.assertEqual(r,cam.outer_start_route(c,route,s,[c],2))
 def test_inputs_preserved(self):
  c=rect(70,30,20,40,'R');c.start_s=12;c.tabs=[10.,50.];before=copy.deepcopy(c)
  cam.generate_gcode([c],settings());self.assertEqual(c,before)

class EnclosedPartTests(unittest.TestCase):
    def setUp(self):
        self.plate=rect(5,5,85,85,"PLATE")
        self.opening=rect(15,15,60,60,"OPENING")
        self.opening.role=self.opening.forced_role="inner"
        self.insert=rect(25,25,30,30,"INSERT")
        self.hole=rect(35,35,6,6,"HOLE")
        self.hole.role=self.hole.forced_role="inner"
        self.contours=[self.plate,self.opening,self.insert,self.hole]
        for c in self.contours:
            c.layer=c.object_name

    def test_inner_through_opening_follows_the_nested_part(self):
        self.opening.cut_order=1
        self.plate.outer_cut_order=1
        for safe in (False,True):
            with self.subTest(outer_safe_strategy=safe):
                config=settings(outer_safe_strategy=safe)
                expected=["HOLE","INSERT","OPENING","PLATE"]
                self.assertEqual([c.layer for c in cam.planned_contours(self.contours,config)],expected)
                code=cam.generate_gcode(self.contours,config)
                self.assertEqual(re.findall(r"^\(Contour .*?layer=([A-Z]+)",code,re.M),expected)

    def test_shallow_opening_does_not_wait_for_nested_part(self):
        self.opening.target_depth=1.
        self.opening.cut_order=1
        seq=cam.planned_contours(self.contours,settings(depth_first_order=True))
        self.assertIs(seq[0],self.opening)

    def test_nested_onion_finish_precedes_opening_through_cut(self):
        code=cam.generate_gcode(self.contours,settings(onion_skin_enabled=True,onion_skin=.5))
        timeline=re.findall(r"^\((Contour|Finish contour) .*?layer=([A-Z]+)",code,re.M)
        self.assertLess(timeline.index(("Finish contour","INSERT")),timeline.index(("Contour","OPENING")))
        self.assertLess(timeline.index(("Contour","OPENING")),timeline.index(("Finish contour","PLATE")))

    def test_split_keeps_the_opening_supported_until_nested_finish(self):
        jobs=cam.machining_jobs(self.contours,settings(onion_split=True,onion_split_percent=25.))
        rough,finish=[cam.generate_gcode(self.contours,config) for _,config in jobs]
        opening=re.search(r"^\(Contour [^\n]*?layer=OPENING,[^\n]*\n.*?(?=^\(Contour |\Z)",rough,re.M|re.S)[0]
        self.assertIn("onion_skin=yes",opening)
        self.assertIn("rough - axial remain",opening)
        self.assertIn("G1 Z-1.5",opening)
        self.assertNotIn("G1 Z-2.2",opening)
        timeline=re.findall(r"^\(Finish contour .*?layer=([A-Z]+)",finish,re.M)
        self.assertLess(timeline.index("INSERT"),timeline.index("OPENING"))
        self.assertLess(timeline.index("OPENING"),timeline.index("PLATE"))

if __name__=='__main__':unittest.main()
