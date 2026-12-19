import unittest
from lente_buff import rectangle, intersects, ppm_from_bgra, clean_profile, tile_layout, load_config

class Tests(unittest.TestCase):
    def test_rectangle(self):
        self.assertEqual(rectangle((10,20),(3,2)), [3,2,7,18])
    def test_overlap(self):
        self.assertTrue(intersects([0,0,10,10],[9,9,10,10]))
        self.assertFalse(intersects([0,0,10,10],[10,0,10,10]))
    def test_pixel_conversion(self):
        self.assertEqual(ppm_from_bgra(bytes([3,2,1,0,6,5,4,0]),2,1),
                         b"P6\n2 1\n255\n\x01\x02\x03\x04\x05\x06")
    def test_invalid_pixel_data(self):
        with self.assertRaises(ValueError):
            ppm_from_bgra(b"",1,1)

    def test_horizontal(self):
        size, boxes = tile_layout([[10,10,40,40],[100,110,40,40]], 2, "Orizzontale")
        self.assertEqual(size,(169,86))
        self.assertEqual(boxes,[(3,3,80,80),(86,3,80,80)])
    def test_vertical(self):
        size, boxes = tile_layout([[10,10,40,40],[100,110,20,30]], 2, "Verticale")
        self.assertEqual(size,(86,149))
        self.assertEqual(boxes,[(3,3,80,80),(23,86,40,60)])
    def test_migrate_old_config(self):
        self.assertEqual(clean_profile({"source":[1,2,40,40]})["sources"],[[1,2,40,40]])
    def test_invalid_regions(self):
        self.assertEqual(clean_profile({"sources":[None,[1,2,0,40],[-2,1,40,40]]})["sources"],[])
    def test_cap_regions(self):
        self.assertEqual(len(clean_profile({"sources":[[1,2,40,40]]*20})["sources"]),12)


class MatcherTests(unittest.TestCase):
    def setUp(self):
        import numpy as np
        from riconoscimento import Template
        self.np=np
        self.rng=np.random.default_rng(42)
        self.icons=[self.rng.integers(0,256,(40,40,3),dtype=np.uint8) for _ in range(3)]
        self.templates=[Template(i) for i in self.icons]

    def test_move_and_missing(self):
        from riconoscimento import match_icons
        screen=self.rng.integers(0,256,(100,320,3),dtype=self.np.uint8)
        screen[3:43,201:241]=self.icons[0]
        screen[51:91,13:53]=self.icons[2]
        self.assertEqual(match_icons(screen,self.templates),[(201,3,40,40),None,(13,51,40,40)])

    def test_counter_changes(self):
        from riconoscimento import match_icons
        icon=self.icons[0].copy()
        icon[28:40,19:40]=255
        screen=self.rng.integers(0,256,(100,320,3),dtype=self.np.uint8)
        screen[15:55,45:85]=icon
        self.assertEqual(match_icons(screen,[self.templates[0]]),[(45,15,40,40)])

    def test_duplicate_ambiguous(self):
        from riconoscimento import match_icons
        screen=self.rng.integers(0,256,(100,320,3),dtype=self.np.uint8)
        screen[3:43,20:60]=self.icons[0]
        screen[51:91,201:241]=self.icons[0]
        self.assertEqual(match_icons(screen,[self.templates[0]]),[None])

    def test_profile_roundtrip(self):
        from riconoscimento import encode_icon
        from lente_buff import clean_profile
        p=clean_profile({"sources":[[10,10,40,40]],"search":[0,0,200,100],
                         "templates":[encode_icon(self.icons[0])],"layout":"Libere",
                         "free_positions":[[100,200]],"zoom":1.5})
        self.assertEqual(p["layout"],"Libere")
        self.assertEqual(p["zoom"],1.5)
        self.assertEqual(p["search"],[0,0,200,100])
        self.assertEqual(p["free_positions"],[[100,200]])

class BorderTests(unittest.TestCase):
    def setUp(self):
        import numpy as np
        from riconoscimento import Template
        self.np=np
        rng=np.random.default_rng(108)
        art=rng.integers(10,230,(40,40),dtype=np.uint8)
        self.green=np.repeat(art[:,:,None],3,axis=2)
        self.purple=self.green.copy()
        for icon,color in ((self.green,(15,175,25)),(self.purple,(170,20,190))):
            icon[:3,:]=color
            icon[:,:3]=color
            icon[:,-3:]=color
            icon[-3:,:]=color
        self.template=Template(self.green)
        self.assertIsNotNone(self.template.border)

    def test_wrong_border_only(self):
        from riconoscimento import match_icons
        screen=self.np.zeros((85,150,3),dtype=self.np.uint8)
        screen[12:52,31:71]=self.purple
        self.assertEqual(match_icons(screen,[self.template]),[None])

    def test_same_symbol_correct_border(self):
        from riconoscimento import match_icons
        screen=self.np.zeros((85,150,3),dtype=self.np.uint8)
        screen[12:52,3:43]=self.purple
        screen[19:59,91:131]=self.green
        self.assertEqual(match_icons(screen,[self.template]),[(91,19,40,40)])

    def test_dimmed_correct_border(self):
        from riconoscimento import match_icons
        screen=self.np.zeros((85,150,3),dtype=self.np.uint8)
        screen[19:59,91:131]=(self.green*.75).astype(self.np.uint8)
        self.assertEqual(match_icons(screen,[self.template]),[(91,19,40,40)])

class VariantTests(unittest.TestCase):
    def setUp(self):
        import numpy as np
        from riconoscimento import Template
        self.np=np
        rng=np.random.default_rng(128)
        self.normal=rng.integers(10,220,(40,40,3),dtype=np.uint8)
        self.changed=rng.integers(10,220,(40,40,3),dtype=np.uint8)
        self.t=Template(self.normal)
        self.alt=Template(self.changed)
        self.screen=np.zeros((100,200,3),dtype=np.uint8)

    def test_variant_found_when_base_absent(self):
        from riconoscimento import match_icons
        self.screen[11:51,63:103]=self.changed
        self.assertEqual(match_icons(self.screen,[self.t]),[None])
        self.assertEqual(match_icons(self.screen,[[self.t,self.alt]]),[(63,11,40,40)])

    def test_same_location_not_ambiguous(self):
        from riconoscimento import match_icons
        self.screen[11:51,63:103]=self.normal
        self.assertEqual(match_icons(self.screen,[[self.t,self.t]]),[(63,11,40,40)])

    def test_different_locations_still_ambiguous(self):
        from riconoscimento import match_icons
        self.screen[11:51,63:103]=self.normal
        self.screen[41:81,130:170]=self.changed
        self.assertEqual(match_icons(self.screen,[[self.t,self.alt]]),[None])

    def test_variants_profile_compatibility(self):
        from riconoscimento import encode_icon
        from lente_buff import clean_profile
        normal=encode_icon(self.normal)
        changed=encode_icon(self.changed)
        data={"sources":[[10,10,40,40]],"search":[0,0,200,100],
              "templates":[normal],"free_positions":[[100,200]],"zoom":1.5}
        self.assertEqual(clean_profile(data)["variants"],[[]])
        data["variants"]=[[changed,"bad"]]
        clean=clean_profile(data)
        self.assertEqual(clean["variants"],[[changed]])
        self.assertEqual(clean["free_positions"],[[100,200]])

class AnimatedTests(unittest.TestCase):
    def setUp(self):
        import numpy as np
        from riconoscimento import AnimatedTemplate
        self.np=np
        yy,xx=np.indices((40,40))
        image=np.zeros((40,40,3),np.uint8)+20
        # A deliberately structured, colored glyph, with counter outside the mask.
        mask=((abs(xx-20)<3)&(abs(yy-18)<13))|((abs(yy-18)<3)&(abs(xx-20)<11))|((abs(xx-yy+6)<2)&(yy<24)&(xx>7))
        image[mask]=(210,165,85)
        image[:2,:]=image[-2:,:]=image[:,:2]=image[:,-2:]=(10,165,20)
        self.image=image
        self.t=AnimatedTemplate(image)
        self.yy,self.xx=yy,xx

    def test_clock_fill_entire_cycle(self):
        from riconoscimento import match_icons
        np=self.np
        angle=(np.arctan2(self.xx-20,20-self.yy)+2*np.pi)%(2*np.pi)
        interior=(self.xx>=2)&(self.xx<38)&(self.yy>=2)&(self.yy<38)
        rng=np.random.default_rng(42)
        for fill in np.linspace(0,1,13):
            for alpha in (.35,.65,.82):
                with self.subTest(fill=fill,alpha=alpha):
                    icon=self.image.copy()
                    mask=(angle<=fill*2*np.pi)&interior
                    icon[mask]=(icon[mask]*(1-alpha)+np.array([255,220,15])*alpha).astype(np.uint8)
                    icon[29:37,25:34]=255
                    screen=rng.integers(0,50,(90,200,3),dtype=np.uint8)
                    screen[11:51,63:103]=icon
                    self.assertEqual(match_icons(screen,[self.t]),[(63,11,40,40)])

    def test_counter_changes_between_cycles(self):
        from riconoscimento import AnimatedTemplate, match_icons
        np=self.np
        digits={
            "1":["010","110","010","010","111"],
            "2":["111","001","111","100","111"],
            "3":["111","001","111","001","111"],
            "4":["101","101","111","001","001"],
            "5":["111","100","111","001","111"],
            "8":["111","101","111","101","111"],
            "0":["111","101","101","101","111"],
        }
        def draw_counter(image, number):
            result=image.copy()
            for i,ch in enumerate(str(number)):
                bits=np.array([[int(v) for v in row] for row in digits[ch]])
                pixels=np.repeat(np.repeat(bits,3,axis=0),3,axis=1).astype(bool)
                x=37-(len(str(number))-i)*10
                result[21:36,x:x+9][pixels]=255
            return result
        ref=draw_counter(self.image,28)
        template=AnimatedTemplate(ref)
        angle=(np.arctan2(self.xx-20,20-self.yy)+2*np.pi)%(2*np.pi)
        interior=(self.xx>=2)&(self.xx<38)&(self.yy>=2)&(self.yy<38)
        rng=np.random.default_rng(42)
        for number in (1,2,3,4,5,8,10,12,23,28):
            for fill in (0,.25,.5,.75,1):
                icon=self.image.copy()
                mask=(angle<=fill*2*np.pi)&interior
                icon[mask]=(icon[mask]*.35+np.array([255,220,15])*.65).astype(np.uint8)
                icon=draw_counter(icon,number)
                screen=rng.integers(0,50,(90,200,3),dtype=np.uint8)
                screen[11:51,63:103]=icon
                with self.subTest(number=number,fill=fill):
                    self.assertEqual(match_icons(screen,[template]),[(63,11,40,40)])
        # Removing the buff should immediately remove its lens match, not
        # freeze a previous stack count.
        screen[11:51,63:103]=0
        self.assertEqual(match_icons(screen,[template]),[None])

    def test_animated_fill_does_not_define_border(self):
        from riconoscimento import AnimatedTemplate, match_icons, hue_distance
        np=self.np
        # The timer covers the right half and is rendered just inside
        # the green frame, exactly where the old wide sampler looked.
        filled=self.image.copy()
        region=filled[2:-2,20:-2]
        region[:]=(region*.35+np.array([180,105,30])*.65).astype(np.uint8)
        template=AnimatedTemplate(filled)
        self.assertIsNotNone(template.border)
        self.assertLess(hue_distance(template.border[0],2.0),.5)
        screen=np.zeros((90,200,3),np.uint8)
        for icon in (filled,self.image):
            screen[11:51,63:103]=icon
            self.assertEqual(match_icons(screen,[template]),[(63,11,40,40)])
        # Still reject another buff's purple border.
        wrong=self.image.copy()
        wrong[:2,:]=wrong[-2:,:]=wrong[:,:2]=wrong[:,-2:]=(170,20,190)
        screen[11:51,63:103]=wrong
        self.assertEqual(match_icons(screen,[template]),[None])

    def test_wrong_border_and_other_glyph(self):
        from riconoscimento import match_icons
        np=self.np
        bad=self.image.copy()
        bad[:2,:]=bad[-2:,:]=bad[:,:2]=bad[:,-2:]=(170,20,190)
        screen=np.zeros((90,200,3),np.uint8)
        screen[11:51,63:103]=bad
        self.assertEqual(match_icons(screen,[self.t]),[None])
        bad=self.image.copy()
        bad[2:-2,2:-2]=20
        bad[7:30,9:13]=(200,150,50)
        screen[11:51,63:103]=bad
        self.assertEqual(match_icons(screen,[self.t]),[None])

    def test_mode_profile_migration(self):
        from riconoscimento import encode_icon
        p={"sources":[[10,10,40,40]],"search":[0,0,200,100],
           "templates":[encode_icon(self.image)]}
        self.assertEqual(clean_profile(p)["modes"],["Standard"])
        p["modes"]=["Animato"]
        self.assertEqual(clean_profile(p)["modes"],["Animato"])

class ManageBuffTests(unittest.TestCase):
    def setUp(self):
        import numpy as np
        from riconoscimento import encode_icon
        rng=np.random.default_rng(515)
        self.refs=[encode_icon(rng.integers(10,240,(40,40,3),dtype=np.uint8)) for _ in range(5)]
        self.cfg=clean_profile({"sources":[[10,10,40,40],[55,10,40,40]],
            "search":[0,0,350,100],"templates":self.refs[:2],
            "variants":[[self.refs[2]],[]],"modes":["Animato","Standard"],
            "free_positions":[[100,200],[300,400]],"fps":12,"zoom":1.5,"layout":"Libere"})

    def test_append_preserves_every_previous_setting(self):
        from lente_buff import append_tracked
        import copy
        old=copy.deepcopy(self.cfg)
        append_tracked(self.cfg,[[100,10,40,40]],[self.refs[3]])
        for key in ("search","free_positions","fps","zoom","layout","position"):
            self.assertEqual(self.cfg[key],old[key])
        for key in ("sources","templates","modes","variants"):
            self.assertEqual(self.cfg[key][:2],old[key])
        self.assertEqual(self.cfg["modes"][2],"Standard")
        self.assertEqual(self.cfg["variants"][2],[])
        self.assertEqual(clean_profile(self.cfg),self.cfg)

    def test_remove_preserves_remaining_slots(self):
        from lente_buff import remove_tracked
        remove_tracked(self.cfg,0)
        self.assertEqual(self.cfg["templates"],[self.refs[1]])
        self.assertEqual(self.cfg["sources"],[[55,10,40,40]])
        self.assertEqual(self.cfg["modes"],["Standard"])
        self.assertEqual(self.cfg["variants"],[[]])
        self.assertEqual(self.cfg["free_positions"],[[300,400]])
        self.assertEqual(self.cfg["search"],[0,0,350,100])

    def test_remove_last_then_append(self):
        from lente_buff import remove_tracked,append_tracked
        remove_tracked(self.cfg,1)
        remove_tracked(self.cfg,0)
        p=clean_profile(self.cfg)
        self.assertEqual(p["search"],[0,0,350,100])
        append_tracked(p,[[10,10,40,40]],[self.refs[4]])
        self.assertEqual(p["templates"],[self.refs[4]])

    def test_invalid_append_is_atomic(self):
        from lente_buff import append_tracked
        import copy
        old=copy.deepcopy(self.cfg)
        with self.assertRaises(ValueError):
            append_tracked(self.cfg,[[100,10,40,40],[340,10,40,40]],self.refs[3:5])
        self.assertEqual(old,self.cfg)
        with self.assertRaises(ValueError):
            append_tracked(self.cfg,[[10,10,40,40]]*11,[self.refs[0]]*11)
        self.assertEqual(old,self.cfg)

class Version06Tests(unittest.TestCase):
    def setUp(self):
        import numpy as np
        from riconoscimento import encode_icon
        rng=np.random.default_rng(42)
        self.refs=[encode_icon(rng.integers(10,240,(40,40,3),dtype=np.uint8)) for _ in range(12)]
        self.boxes=[[5+45*(i%6),5+45*(i//6),40,40] for i in range(12)]
        self.data={"sources":self.boxes,"search":[0,0,350,100],
                   "templates":self.refs,"modes":["Animato"]+["Standard"]*11,
                   "zoom":2,"fps":12}

    def test_twelve_saved_and_migrated(self):
        p=clean_profile(self.data)
        self.assertEqual(len(p["sources"]),12)
        self.assertEqual(len(p["templates"]),12)
        self.assertEqual(p["modes"][0],"Animato")
        self.assertEqual(p["slot_options"],[{"name":"","zoom":None,"hide":False,"alert":False}]*12)

    def test_custom_values_and_layout(self):
        from lente_buff import effective_zooms
        self.data["slot_options"]=[{"name":"Sopraffazione","zoom":1.5,"hide":True},
                                   {"name":"Gar","zoom":1,"hide":True},
                                   {"name":"" ,"zoom":99,"hide":1}]
        p=clean_profile(self.data)
        self.assertEqual(p["slot_options"][0],{"name":"Sopraffazione","zoom":1.5,"hide":True,"alert":False})
        self.assertEqual(p["slot_options"][2],{"name":"","zoom":None,"hide":False,"alert":False})
        z=effective_zooms(p,2)
        self.assertEqual(z[:3],[1.5,1,2])
        size,tiles=tile_layout(p["sources"][:2],2,"Orizzontale",z[:2])
        self.assertEqual(tiles,[(3,3,60,60),(66,13,40,40)])
        self.assertEqual(size,(109,66))
        size,tiles=tile_layout(p["sources"][:2],2,"Verticale",z[:2])
        self.assertEqual(tiles,[(3,3,60,60),(13,66,40,40)])
        self.assertEqual(size,(66,109))

    def test_append_remove_stays_aligned(self):
        from lente_buff import append_tracked,remove_tracked
        p=clean_profile({"sources":self.boxes[:1],"search":[0,0,350,100],
                         "templates":self.refs[:1],"slot_options":[{"name":"Gar","zoom":3,"hide":True}]})
        append_tracked(p,self.boxes[1:],self.refs[1:])
        self.assertEqual(len(p["slot_options"]),12)
        self.assertTrue(p["slot_options"][0]["hide"])
        p["slot_options"][1]["name"]="Secondo"
        remove_tracked(p,0)
        self.assertEqual(p["slot_options"][0]["name"],"Secondo")
        self.assertEqual(p["templates"][0],self.refs[1])
        self.assertEqual(clean_profile(p),p)

    def test_precision_corners(self):
        from lente_buff import precision_geometry
        for x,y in [(0,0),(1919,1079),(960,500),(0,1079),(1919,0)]:
            sx,sy,cw,ch,px,py,cx,cy=precision_geometry(x,y,1920,1080)
            self.assertTrue(0<=sx<=x<sx+cw<=1920)
            self.assertTrue(0<=sy<=y<sy+ch<=1080)
            self.assertTrue(0<=px and px+cw*4+4<=1920)
            self.assertTrue(44<=py and py+ch*4+26<=1080)
            self.assertEqual(cx,(x-sx)*4+2)
            self.assertEqual(cy,(y-sy)*4+2)
            self.assertFalse(px<=x<px+cw*4+4 and py<=y<py+ch*4+26)

    def test_hide_missing_only_when_locked(self):
        from lente_buff import App
        from types import SimpleNamespace
        app=App.__new__(App)
        app.cfg=clean_profile(self.data)
        app.cfg["slot_options"][0]["hide"]=True
        app.lock=SimpleNamespace(get=lambda:True)
        app.layout=SimpleNamespace(get=lambda:"Orizzontale")
        self.assertTrue(app.hide_missing(0))
        self.assertFalse(app.hide_missing(1))
        self.assertTrue(app.uses_slot_windows())
        app.lock=SimpleNamespace(get=lambda:False)
        self.assertFalse(app.hide_missing(0))

    def test_grouped_and_free_positions_with_independent_zoom(self):
        from lente_buff import App
        from types import SimpleNamespace
        app=App.__new__(App)
        app.cfg=clean_profile({"sources":self.boxes[:2],"search":[0,0,350,100],
            "templates":self.refs[:2],"position":[50,100],
            "free_positions":[[300,400],[850,500]],
            "slot_options":[{"zoom":1.5,"hide":True},{"zoom":1}]})
        app.screen=SimpleNamespace(dimensions=lambda:(1920,1080))
        app.zoom=SimpleNamespace(get=lambda:2)
        app.layout=SimpleNamespace(get=lambda:"Orizzontale")
        geometries=[[],[]]
        app.free_windows=[(SimpleNamespace(geometry=geometries[0].append),None),
                          (SimpleNamespace(geometry=geometries[1].append),None)]
        self.assertTrue(app.place())
        self.assertEqual(app.slot_rects,[[53,103,60,60],[116,113,40,40]])
        self.assertEqual(app.tiles,[(0,0,60,60),(0,0,40,40)])
        app.layout=SimpleNamespace(get=lambda:"Libere")
        self.assertTrue(app.place())
        self.assertEqual(app.slot_rects,[[300,400,64,64],[850,500,44,44]])
        self.assertEqual(app.cfg["free_positions"],[[300,400],[850,500]])

    def test_hidden_window_reopens_with_current_lock(self):
        from lente_buff import App
        from types import SimpleNamespace
        app=App.__new__(App)
        calls=[]
        win=SimpleNamespace(deiconify=lambda:calls.append("show"),withdraw=lambda:calls.append("hide"),lift=lambda:calls.append("lift"))
        app.free_windows=[(win,None)]
        app.shown_slots=set()
        app.screen=SimpleNamespace(clickthrough=lambda win,active:calls.append(("lock",active)) or True)
        app.lock=SimpleNamespace(get=lambda:True)
        self.assertTrue(app.set_slot_visible(0,True))
        self.assertIn(0,app.shown_slots)
        app.set_slot_visible(0,False)
        self.assertNotIn(0,app.shown_slots)
        app.lock=SimpleNamespace(get=lambda:False)
        self.assertTrue(app.set_slot_visible(0,True))
        self.assertIn(("lock",False),calls)

class Version07Tests(unittest.TestCase):
    def setUp(self):
        import numpy as np
        from riconoscimento import encode_icon
        rng=np.random.default_rng(42)
        self.refs=[encode_icon(rng.integers(10,240,(40,40,3),dtype=np.uint8)) for _ in range(2)]
        self.p=clean_profile({"sources":[[10,10,40,40],[60,10,40,40]],"search":[0,0,120,80],
            "templates":self.refs,"slot_options":[{"name":"Gar","zoom":1.5,"alert":True}],
            "modes":["Animato","Standard"],"free_positions":[[300,400],[850,500]]})

    def test_move_clamps_and_size_unchanged(self):
        from lente_buff import adjust_rectangle
        self.assertEqual(adjust_rectangle([10,10,40,40],200,-100,"move",[0,0,100,100]),[60,0,40,40])
        self.assertEqual(adjust_rectangle([10,10,40,40],1,5,"move",[0,0,100,100]),[11,15,40,40])

    def test_resize_all_corners(self):
        from lente_buff import adjust_rectangle
        r=[20,20,40,40]
        b=[0,0,100,100]
        self.assertEqual(adjust_rectangle(r,-5,4,"nw",b),[15,24,45,36])
        self.assertEqual(adjust_rectangle(r,10,8,"se",b),[20,20,50,48])
        self.assertEqual(adjust_rectangle(r,-100,-100,"se",b),[20,20,12,12])
        self.assertEqual(adjust_rectangle(r,100,100,"ne",b),[20,48,80,12])

    def test_area_relocation_preserves_templates_options_positions(self):
        from lente_buff import relocate_search
        import copy
        old=copy.deepcopy(self.p)
        relocate_search(self.p,[700,500,130,80])
        self.assertEqual(self.p["search"],[700,500,130,80])
        self.assertTrue(all(r[:2]==[700,500] for r in self.p["sources"]))
        for key in old:
            if key not in ("search","sources"):
                self.assertEqual(self.p[key],old[key])
        self.assertEqual(clean_profile(self.p),self.p)

    def test_area_relocation_invalid_atomic(self):
        from lente_buff import relocate_search
        import copy
        old=copy.deepcopy(self.p)
        for area in ([10,10,30,30],[-1,0,100,100],[],[0,0,1200,100]):
            with self.assertRaises(ValueError): relocate_search(self.p,area)
        self.assertEqual(self.p,old)

    def test_profile_roundtrip(self):
        from lente_buff import profile_export,profile_import
        import json
        self.assertEqual(profile_import(json.loads(json.dumps(profile_export("Druido",self.p)))),("Druido",self.p))

    def test_import_rejects_bad_data(self):
        from lente_buff import profile_export,profile_import
        for data in ({},[],{"format":"LenteBuff-profile","version":2,"profile":self.p}):
            with self.assertRaises(ValueError): profile_import(data)
        data=profile_export("Druido",self.p)
        data["profile"]["templates"][0]="bad"
        with self.assertRaises(ValueError): profile_import(data)

class Version071Tests(unittest.TestCase):
    def test_replace_one_slot_preserves_everything_else(self):
        from lente_buff import replace_slot_crop
        from riconoscimento import encode_icon
        import numpy as np,copy
        rng=np.random.default_rng(71)
        ref=encode_icon(rng.integers(10,240,(40,40,3),dtype=np.uint8))
        new=encode_icon(rng.integers(10,240,(38,38,3),dtype=np.uint8))
        other=encode_icon(rng.integers(10,240,(40,40,3),dtype=np.uint8))
        p=clean_profile({"sources":[[10,10,40,40],[60,10,40,40]],"search":[0,0,120,80],
            "templates":[ref,other],"variants":[[other],[]],
            "slot_options":[{"name":"Sopraffazione","zoom":1.5,"hide":True}],
            "modes":["Animato","Standard"],"free_positions":[[300,400],[850,500]]})
        old=copy.deepcopy(p)
        replace_slot_crop(p,0,[11,12,38,38],new)
        self.assertEqual(p["sources"],[[11,12,38,38],[60,10,40,40]])
        self.assertEqual(p["templates"],[new,other])
        self.assertEqual(p["variants"],[[],[]])
        for key in p:
            if key not in ("sources","templates","variants"):
                self.assertEqual(p[key],old[key])
        self.assertEqual(clean_profile(p),p)
        before=copy.deepcopy(p)
        with self.assertRaises(ValueError): replace_slot_crop(p,0,[11,12,50,50],new)
        self.assertEqual(p,before)

    def test_selector_click_nudge_and_enlarged_preview_drag(self):
        # Exercise the actual selector callbacks with lightweight Tk stubs.
        from lente_buff import App
        from types import SimpleNamespace
        from unittest.mock import patch
        class Widget:
            def __init__(self,*args,**kwargs):
                self.bindings={}
                self.ids=0
                self.tk=SimpleNamespace(call=lambda *a:None)
            def bind(self,event,callback): self.bindings[event]=callback
            def __getattr__(self,name):
                if name.startswith("create_"):
                    def create(*a,**kw):
                        self.ids+=1
                        return self.ids
                    return create
                return lambda *a,**kw:None
        canvas=Widget()
        top=Widget()
        app=App.__new__(App)
        app.screen=SimpleNamespace(dimensions=lambda:(1280,720),capture=lambda r:b"fake")
        app.root=Widget()
        app.cfg=clean_profile({})
        app.training=False
        app.adding=False
        app.rearea=False
        app.reslot=None
        app.finish_selection=lambda accepted:setattr(app,"accepted",accepted)
        def event(x=0,y=0,keysym="",state=0):
            return SimpleNamespace(x=x,y=y,keysym=keysym,state=state)
        with patch("lente_buff.tk.Toplevel",return_value=top), patch("lente_buff.tk.Canvas",return_value=canvas), patch("lente_buff.tk.PhotoImage",side_effect=Widget):
            app.open_selector()
            # First new selection 40x40.
            canvas.bindings["<ButtonPress-1>"](event(100,100))
            canvas.bindings["<B1-Motion>"](event(140,140))
            canvas.bindings["<ButtonRelease-1>"](event(140,140))
            # Direct click inside the already-drawn original must not create another.
            canvas.bindings["<ButtonPress-1>"](event(120,120))
            canvas.bindings["<ButtonRelease-1>"](event(120,120))
            top.bindings["<Right>"](event(keysym="Right"))
            # At 6x, dragging by 6 pixels in the floating preview shifts original 1px.
            # Panel is on bottom-right, image origin (850,372); center maps to original.
            canvas.bindings["<ButtonPress-1>"](event(1006,528))
            canvas.bindings["<B1-Motion>"](event(1012,528))
            canvas.bindings["<ButtonRelease-1>"](event(1012,528))
            top.bindings["<Return>"](event())
        self.assertTrue(app.accepted)
        self.assertEqual(app.cfg["sources"],[[102,100,40,40]])

class Version072Tests(unittest.TestCase):
    def setUp(self):
        import numpy as np
        from riconoscimento import encode_icon
        rng=np.random.default_rng(72)
        self.images=[rng.integers(10,240,(40,40,3),dtype=np.uint8) for _ in range(3)]
        refs=[encode_icon(im) for im in self.images]
        self.cfg=clean_profile({"sources":[[10,12,40,40],[60,10,40,40]],"search":[0,0,120,80],
            "templates":[refs[0],refs[2]],"variants":[[refs[1]],[]],
            "slot_options":[{"name":"Sopraffazione","zoom":1.5,"hide":True}],
            "modes":["Animato","Standard"],"free_positions":[[300,400],[850,500]]})

    def test_trim_retains_variants_and_settings(self):
        from lente_buff import trim_slot_crop
        from riconoscimento import decode_icon
        import numpy as np,copy
        old=copy.deepcopy(self.cfg)
        trim_slot_crop(self.cfg,0,[2,3,1,4])
        self.assertEqual(self.cfg["sources"],[[12,15,37,33],[60,10,40,40]])
        np.testing.assert_array_equal(decode_icon(self.cfg["templates"][0],37,33),self.images[0][3:36,2:39])
        np.testing.assert_array_equal(decode_icon(self.cfg["variants"][0][0],37,33),self.images[1][3:36,2:39])
        for key in ("slot_options","modes","free_positions","search"):
            self.assertEqual(self.cfg[key],old[key])
        self.assertEqual(self.cfg["templates"][1],old["templates"][1])
        self.assertEqual(clean_profile(self.cfg),self.cfg)

    def test_invalid_margins_and_noop_atomic(self):
        from lente_buff import trim_slot_crop
        import copy
        old=copy.deepcopy(self.cfg)
        for margins in ([-1,0,0,0],[29,0,0,0],[0,30,0,1],[0.2,0,0,0],[1,2]):
            with self.assertRaises(ValueError):
                trim_slot_crop(self.cfg,0,margins)
            self.assertEqual(self.cfg,old)
        trim_slot_crop(self.cfg,0,[0,0,0,0])
        self.assertEqual(self.cfg,old)

    def test_trimmed_icon_still_detects_in_source_pixels(self):
        from lente_buff import trim_slot_crop
        from riconoscimento import Template,decode_icon,match_icons
        import numpy as np
        self.cfg["modes"][0]="Standard"
        trim_slot_crop(self.cfg,0,[2,3,1,4])
        rng=np.random.default_rng(355)
        screen=rng.integers(0,256,(100,180,3),dtype=np.uint8)
        screen[25:65,71:111]=self.images[0]
        self.assertEqual(match_icons(screen,[[Template(decode_icon(self.cfg["templates"][0],37,33))]]),[(73,28,37,33)])


class QuickCaptureTests(unittest.TestCase):
    def setUp(self):
        import numpy as np
        from riconoscimento import write_ppm
        self.image=np.random.default_rng(31).integers(0,256,(50,100,3),dtype=np.uint8)
        self.frame=write_ppm(self.image)
        self.area=[200,700,100,50]

    def test_capture_crop_preview_has_context_and_pixel_mapping(self):
        from lente_buff import capture_preview_geometry
        r=[20,15,34,32]
        sx,sy,cw,ch,z=capture_preview_geometry(r,100,50,300,260)
        self.assertEqual((sx,sy,cw,ch),(14,9,46,41))
        self.assertEqual(z,6)
        self.assertEqual((sx+(r[0]-sx)*z//z,sy+(r[1]-sy)*z//z),(20,15))
        self.assertEqual(capture_preview_geometry([0,0,20,20],30,30)[:4],(0,0,26,26))
        self.assertEqual(capture_preview_geometry([10,10,20,20],30,30)[:4],(4,4,26,26))

    def test_capture_crop_preview_handles(self):
        from lente_buff import capture_crop_handle,adjust_rectangle,capture_crop_valid
        r=[20,10,30,30]
        self.assertEqual(capture_crop_handle(r,20,10),"nw")
        self.assertEqual(capture_crop_handle(r,50,40),"se")
        self.assertEqual(capture_crop_handle(r,50,25),"e")
        self.assertEqual(capture_crop_handle(r,35,25),"move")
        self.assertIsNone(capture_crop_handle(r,5,5))
        self.assertEqual(adjust_rectangle(r,1,1,"nw",[0,0,100,50]),[21,11,29,29])
        self.assertTrue(capture_crop_valid(r,100,50))
        self.assertFalse(capture_crop_valid([0,0,101,20],200,50))
        self.assertFalse(capture_crop_valid([0,0,11,20],200,50))

    def test_capture_canvas_is_child_of_viewport(self):
        from unittest.mock import patch, Mock
        from lente_buff import make_capture_canvas
        body=Mock()
        with patch("lente_buff.ttk.Frame") as frame, patch("lente_buff.tk.Canvas") as canvas, patch("lente_buff.ttk.Scrollbar"):
            result=make_capture_canvas(body,350,90,1920,1080,2)
            self.assertIs(result,canvas.return_value)
            self.assertIs(canvas.call_args.args[0],frame.return_value)
            self.assertEqual(canvas.call_args.kwargs["scrollregion"],(0,0,700,180))
            self.assertNotIn("in_",result.pack.call_args.kwargs)

    def test_inbox_evict_and_clear(self):
        from lente_buff import CaptureInbox, QUICK_LIMIT
        box=CaptureInbox()
        for i in range(QUICK_LIMIT+2):
            box.add(str(i),self.area,[self.frame])
        self.assertEqual(len(box.items),QUICK_LIMIT)
        self.assertEqual(box.items[0]["profile"],"2")
        self.assertEqual(box.bytes,QUICK_LIMIT*len(self.frame))
        box.clear()
        self.assertEqual((len(box.items),box.bytes),(0,0))

    def test_inbox_byte_limit(self):
        from unittest.mock import patch
        from lente_buff import CaptureInbox
        box=CaptureInbox()
        with patch("lente_buff.QUICK_MEMORY",10):
            box.add("A",self.area,[b"1234"])
            box.add("B",self.area,[b"1234567"])
            self.assertEqual([c["profile"] for c in box.items],["B"])
            with self.assertRaises(ValueError):
                box.add("C",self.area,[b"12345678901"])

    def test_crop_and_variant_keep_old_settings(self):
        from lente_buff import CaptureInbox,captured_icon,append_tracked,add_captured_variant
        from riconoscimento import decode_icon
        import numpy as np
        box=CaptureInbox()
        box.add("A",self.area,[self.frame])
        item=box.items[0]
        r,ref=captured_icon(item,0,[5,6,20,20])
        self.assertEqual(r,[205,706,20,20])
        np.testing.assert_array_equal(decode_icon(ref,20,20),self.image[6:26,5:25])
        cfg=clean_profile({})
        cfg["search"]=self.area.copy()
        append_tracked(cfg,[r],[ref])
        cfg["slot_options"][0]["name"]="Gar"
        cfg["slot_options"][0]["zoom"]=1.5
        r2,ref2=captured_icon(item,0,[30,6,20,20])
        add_captured_variant(cfg,0,ref2)
        append_tracked(cfg,[r2],[ref2])
        self.assertEqual(cfg["slot_options"][0]["name"],"Gar")
        self.assertEqual(cfg["slot_options"][0]["zoom"],1.5)
        self.assertEqual(cfg["variants"][0],[ref2])
        self.assertEqual(cfg["templates"],[ref,ref2])
        with self.assertRaises(ValueError):
            add_captured_variant(cfg,0,ref2)

    def test_bad_crop(self):
        from lente_buff import CaptureInbox,captured_icon
        box=CaptureInbox()
        box.add("A",self.area,[self.frame])
        for r in ([0,0,8,20],[90,0,20,20],[-1,0,20,20],[0,0,20.0,20]):
            with self.assertRaises(ValueError):
                captured_icon(box.items[0],0,r)

    def fake_app(self):
        from types import SimpleNamespace
        from lente_buff import App,CaptureInbox
        from unittest.mock import Mock
        a=App.__new__(App)
        a.quick_active=a.selecting=a.recording=a.visible=False
        a.active="Druido"
        a.cfg={"search":self.area.copy()}
        a.inbox=CaptureInbox()
        a.screen=SimpleNamespace(dimensions=lambda:(1920,1080),capture=Mock(return_value=self.frame))
        a.pending=[]
        a.root=SimpleNamespace(after=lambda ms,fn:a.pending.append(fn),grab_current=lambda:None)
        a.update_inbox=Mock()
        return a

    def test_photo_and_sequence_without_focus(self):
        from lente_buff import QUICK_SECONDS,QUICK_FPS
        a=self.fake_app()
        a.start_quick_capture()
        self.assertEqual(len(a.inbox.items[0]["frames"]),1)
        self.assertFalse(a.quick_active)
        a.start_quick_capture(True)
        a.start_quick_capture(True)
        while a.pending:
            a.pending.pop(0)()
        self.assertEqual(len(a.inbox.items[-1]["frames"]),QUICK_SECONDS*QUICK_FPS)
        self.assertEqual(len(a.inbox.items),2)
        self.assertFalse(a.quick_active)

    def test_overlay_conflict_and_area_change(self):
        a=self.fake_app()
        a.visible=True
        a.overlay_bounds=lambda:[self.area]
        a.start_quick_capture()
        a.screen.capture.assert_not_called()
        a.visible=False
        a.start_quick_capture(True)
        a.cfg["search"]=[0,0,100,50]
        a.pending.pop(0)()
        self.assertFalse(a.quick_active)
        self.assertEqual(len(a.inbox.items),0)


class ReleaseTests(unittest.TestCase):
    def tearDown(self):
        from lingua import set_language
        set_language("it")

    def test_language_choice_is_reversible(self):
        from lingua import set_language,tr,canonical_choice
        from lente_buff import MODES,clean_profile
        set_language("en")
        self.assertEqual(tr("Mostra lente"),"Show lens")
        self.assertEqual(tr("Animato tollerante"),"Animated tolerant")
        self.assertEqual(canonical_choice(tr("Animato tollerante"),MODES),"Animato tollerante")
        layouts=("Orizzontale","Verticale","Libere")
        self.assertEqual(canonical_choice(tr("Libere"),layouts),"Libere")
        self.assertEqual(clean_profile({"layout":"Libere"})["layout"],"Libere")
        set_language("it")
        self.assertEqual(tr("Mostra lente"),"Mostra lente")

    def test_language_saved_and_old_profiles(self):
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        from pathlib import Path
        import json
        from lente_buff import load_language,load_config
        with TemporaryDirectory() as td:
            p=Path(td)/"impostazioni.json"
            with patch("lente_buff.CONFIG",p):
                self.assertEqual(load_language(),"it")
                p.write_text(json.dumps({"active":"Druido","profiles":{"Druido":{"layout":"Libere"}},"language":"en"}))
                self.assertEqual(load_language(),"en")
                self.assertEqual(load_config()[1]["Druido"]["layout"],"Libere")
                p.write_text(json.dumps({"language":"unknown"}))
                self.assertEqual(load_language(),"it")

    def test_release_excludes_private_data(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from zipfile import ZipFile
        from crea_release import make_release,DOCS
        import hashlib
        with TemporaryDirectory() as td:
            p=Path(td)
            (p/"dist").mkdir()
            (p/"dist"/"LenteBuff.exe").write_bytes(b"test executable placeholder")
            (p/"dist"/"THIRD_PARTY_NOTICES.txt").write_text("test notices")
            (p/"dist"/"impostazioni.json").write_text("private profile")
            for doc in DOCS:
                if doc!="THIRD_PARTY_NOTICES.txt": (p/doc).write_text("test doc")
            out=make_release(p)
            with ZipFile(out) as z:
                self.assertEqual(set(z.namelist()),set(DOCS)|{"LenteBuff.exe"})
                self.assertIsNone(z.testzip())
            self.assertTrue(out.with_suffix(".zip.sha256").read_text().startswith(hashlib.sha256(out.read_bytes()).hexdigest()))


if __name__ == "__main__":
    unittest.main()
