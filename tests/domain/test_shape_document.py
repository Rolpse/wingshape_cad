import copy
import json
import unittest
from pathlib import Path

from src.domain.shape_document import (
    ShapeDocumentError, apply_variant, convert_length, load_schema, loads_document,
    validate_document, validate_shape_document, import_legacy_board_json, dumps_document,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "examples" / "domain"


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class ShapeDocumentSchemaTests(unittest.TestCase):
    def test_schema_is_draft_2020_12_and_well_formed(self):
        schema = load_schema()
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema dependency not installed")
        jsonschema.Draft202012Validator.check_schema(schema)

    def test_three_product_fixtures_validate(self):
        for name in ("surfboard-0.1.json", "wingfoil-board-0.1.json", "foil-assembly-0.1.json"):
            with self.subTest(name=name):
                doc=fixture(name)
                self.assertEqual(validate_document(doc), [])
                try:
                    import jsonschema
                except ImportError:
                    continue
                jsonschema.Draft202012Validator(load_schema(doc["schema_version"])).validate(doc)

    def test_round_trip_preserves_semantic_ids_and_handles(self):
        original=fixture("wingfoil-board-0.1.json")
        loaded=loads_document(dumps_document(original))
        self.assertEqual(original["model_id"],loaded["model_id"])
        self.assertEqual([c["id"] for c in original["curves"]],[c["id"] for c in loaded["curves"]])
        self.assertEqual(original["curves"][0]["anchors"],loaded["curves"][0]["anchors"])
        self.assertEqual([s["id"] for s in original["board"]["stations"]],[s["id"] for s in loaded["board"]["stations"]])

    def test_units_convert_once_to_mm(self):
        self.assertAlmostEqual(convert_length(1,"m"),1000)
        self.assertAlmostEqual(convert_length(1,"in"),25.4)
        self.assertAlmostEqual(convert_length(1,"ft"),304.8)
        with self.assertRaises(ValueError):
            convert_length(1,"yard")

    def test_duplicate_ids_rejected(self):
        doc=fixture("surfboard-0.1.json")
        doc["board"]["stations"][0]["id"]=doc["curves"][0]["anchors"][0]["id"]
        self.assertTrue(any("duplicate semantic id" in e for e in validate_document(doc)))

    def test_bad_frame_basis_rejected(self):
        doc=fixture("surfboard-0.1.json")
        doc["frames"][0]["basis_axes"][0]=[2,0,0]
        self.assertTrue(any("orthonormal" in e or "determinant" in e for e in validate_document(doc)))

    def test_outline_self_intersection_rejected_with_curve_id(self):
        doc=fixture("surfboard-0.1.json")
        outline=doc["curves"][0]
        points=[[0,0],[100,100],[0,100],[100,0]]
        outline["anchors"]=[]
        for i,p in enumerate(points):
            outline["anchors"].append({"id":f"bowtie-anchor-{i}","position":p,"incoming_handle":p[:],"outgoing_handle":p[:],"continuity":"corner"})
        errors=validate_document(doc)
        self.assertTrue(any("curve curve-outline: self-intersection" in e for e in errors),errors)

    def test_deck_bottom_crossing_rejected(self):
        doc=fixture("surfboard-0.1.json")
        station=doc["board"]["stations"][2]
        station["deck_profile"]={"kind":"single_concave","depth_mm":80,"half_width_u":0.6}
        self.assertTrue(any("crossing/thickness" in e for e in validate_document(doc)))

    def test_declared_symmetric_section_rejects_asymmetric_profile(self):
        doc=fixture("surfboard-0.1.json")
        station=doc["board"]["stations"][1]
        station["bottom_profile"]={"kind":"v","left_depth_mm":1,"right_depth_mm":3}
        station["symmetry"]="symmetric"
        self.assertTrue(any("asymmetric profile declared symmetric" in e for e in validate_document(doc)))

    def test_missing_outline_reference_rejected(self):
        doc=fixture("surfboard-0.1.json")
        doc["board"]["outline_curve_id"]="missing-outline"
        self.assertTrue(any("closed 2D curve" in e for e in validate_document(doc)))

    def test_feature_graph_cycles_rejected(self):
        doc=fixture("surfboard-0.1.json")
        doc["feature_graph"]["nodes"]=[
            {"id":"feature-a","type":"custom","inputs":["feature-b"],"outputs":[],"parameters":{},"revision":0,"enabled":True},
            {"id":"feature-b","type":"custom","inputs":["feature-a"],"outputs":[],"parameters":{},"revision":0,"enabled":True},
        ]
        errors=validate_document(doc)
        self.assertTrue(any("feature graph cycle" in e for e in errors),errors)

    def test_variant_changes_copy_without_mutating_base(self):
        base=fixture("surfboard-0.1.json")
        original=json.dumps(base,sort_keys=True)
        variant=base["variants"][0]
        changed=apply_variant(base,variant)
        self.assertEqual(base["board"]["stations"][2]["width_mm"],480)
        self.assertEqual(changed["board"]["stations"][2]["width_mm"],500)
        self.assertEqual(original,json.dumps(base,sort_keys=True))
        validate_shape_document(changed)

    def test_variant_cannot_change_identity(self):
        base=fixture("surfboard-0.1.json")
        variant={"changes":[{"target_id":"station-2","operation":"set","field_path":["id"],"value":"other"}]}
        with self.assertRaises(ShapeDocumentError):
            apply_variant(base,variant)

    def test_foil_station_frame_span_projection_must_match(self):
        doc=fixture("foil-assembly-0.1.json")
        component=doc["foil_assembly"]["components"][0]
        station=component["stations"][0]
        frame=next(fr for fr in doc["frames"] if fr["id"]==station["frame_id"])
        frame["origin_mm"][1]+=10
        self.assertTrue(any("frame origin span projection" in e for e in validate_document(doc)))

    def test_foil_section_frame_normal_must_align_with_span_axis(self):
        doc=fixture("foil-assembly-0.1.json")
        component=doc["foil_assembly"]["components"][0]
        station=component["stations"][0]
        frame=next(fr for fr in doc["frames"] if fr["id"]==station["frame_id"])
        frame["basis_axes"]=[[1,0,0],[0,1,0],[0,0,1]]
        self.assertTrue(any("section-frame normal must align" in e for e in validate_document(doc)))

    def test_foil_attachment_cycle_rejected(self):
        doc=fixture("foil-assembly-0.1.json")
        comps=doc["foil_assembly"]["components"]
        comps[0]["attachment"]["parent_component_id"]=comps[1]["id"]
        comps[1]["attachment"]["parent_component_id"]=comps[0]["id"]
        self.assertTrue(any("attachment cycle" in e for e in validate_document(doc)))

    def test_smooth_aligned_handles_accept_unequal_lengths(self):
        doc=fixture("surfboard-0.1.json")
        anchor=doc["curves"][1]["anchors"][1]
        x,z=anchor["position"]
        anchor["incoming_handle"]=[x-10,z]
        anchor["outgoing_handle"]=[x+25,z]
        anchor["continuity"]="smooth_aligned"
        self.assertEqual(validate_document(doc),[])

    def test_smooth_aligned_rejects_non_collinear_handles(self):
        doc=fixture("surfboard-0.1.json")
        anchor=doc["curves"][1]["anchors"][1]
        x,z=anchor["position"]
        anchor["incoming_handle"]=[x-10,z]
        anchor["outgoing_handle"]=[x,z+10]
        anchor["continuity"]="smooth_aligned"
        self.assertTrue(any("not opposed/collinear" in e for e in validate_document(doc)))

    def test_symmetric_handles_reject_unequal_lengths(self):
        doc=fixture("surfboard-0.1.json")
        anchor=doc["curves"][1]["anchors"][1]
        x,z=anchor["position"]
        anchor["incoming_handle"]=[x-10,z]
        anchor["outgoing_handle"]=[x+25,z]
        anchor["continuity"]="symmetric"
        self.assertTrue(any("symmetric handles differ" in e for e in validate_document(doc)))

    def test_schema_rejects_unknown_document_field(self):
        doc=fixture("surfboard-0.1.json")
        doc["unexpected_field"]=True
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema dependency not installed")
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.Draft202012Validator(load_schema()).validate(doc)

    def test_variant_remove_optional_curve_frame(self):
        base=fixture("surfboard-0.1.json")
        variant={"changes":[{"target_id":"curve-rocker","operation":"remove","field_path":["frame_id"]}]}
        changed=apply_variant(base,variant)
        self.assertNotIn("frame_id",changed["curves"][1])
        self.assertIn("frame_id",base["curves"][1])
        validate_shape_document(changed)

    def test_missing_feature_input_rejected(self):
        doc=fixture("surfboard-0.1.json")
        doc["feature_graph"]["nodes"]=[{"id":"feature-1","type":"custom","inputs":["missing-semantic"],"outputs":[],"parameters":{},"revision":0,"enabled":True}]
        self.assertTrue(any("missing semantic input" in e for e in validate_document(doc)))

    def test_legacy_import_deterministic_and_source_preserved(self):
        legacy={"name":"Legacy test","perimeter_samples":48,"longitudinal_samples_per_interval":8,
                "stations":[{"x_mm":-300,"width_mm":0,"thickness_mm":50},
                           {"x_mm":-150,"width_mm":200,"thickness_mm":55,"bottom_z_mm":2},
                           {"x_mm":0,"width_mm":300,"thickness_mm":60,"bottom_z_mm":4,"deck_crown_mm":3,"bottom_concave_mm":1},
                           {"x_mm":150,"width_mm":200,"thickness_mm":55,"bottom_z_mm":2},
                           {"x_mm":300,"width_mm":0,"thickness_mm":50}]}
        one=import_legacy_board_json(legacy)
        two=import_legacy_board_json(legacy)
        self.assertEqual(one["model_id"],two["model_id"])
        self.assertEqual(one["board"]["stations"][0]["width_mm"],0.001)
        self.assertEqual(one["board"]["legacy_source"],legacy)
        self.assertEqual(one["mirror_constraints"],[])
        self.assertTrue(any(v["code"]=="LEGACY_APPROX" for v in one["derived"]["validation"]))
        validate_shape_document(one)


    def test_v02_mirror_constraint_round_trip_preserves_ids_axis_and_revision(self):
        doc=fixture("wingfoil-board-0.1.json")
        doc["schema_version"]="0.2.0"
        anchors=doc["curves"][0]["anchors"]
        pairs=[]
        for index in range(len(anchors)//2):
            left,right=anchors[index],anchors[-index-1]
            right["position"]=[left["position"][0],-left["position"][1]]
            right["incoming_handle"]=[left["outgoing_handle"][0],-left["outgoing_handle"][1]]
            right["outgoing_handle"]=[left["incoming_handle"][0],-left["incoming_handle"][1]]
            pairs.append({"id":f"pair-{index}","left_anchor_id":left["id"],"right_anchor_id":right["id"]})
        doc["mirror_constraints"]=[{"id":"mirror-outline-1","curve_id":doc["curves"][0]["id"],"enabled":True,"revision":3,
          "axis":{"type":"board_centerline_y0"},"centerline_anchor_ids":[],"anchor_pairs":pairs}]
        loaded=loads_document(dumps_document(doc))
        self.assertEqual(loaded["mirror_constraints"],doc["mirror_constraints"])
        self.assertEqual(validate_document(loaded),[])

    def test_v02_malformed_mirror_anchor_vector_is_rejected_without_crashing(self):
        doc=fixture("wingfoil-board-0.1.json"); doc["schema_version"]="0.2.0"
        anchors=doc["curves"][0]["anchors"]
        anchors[0].pop("incoming_handle")
        doc["mirror_constraints"]=[{"id":"mc","curve_id":"curve-outline","enabled":True,"revision":0,
          "axis":{"type":"board_centerline_y0"},"centerline_anchor_ids":[],
          "anchor_pairs":[{"id":"p","left_anchor_id":anchors[0]["id"],"right_anchor_id":anchors[-1]["id"]}]}]
        errors=validate_document(doc)
        self.assertTrue(any("JSON Schema" in error for error in errors))
        self.assertTrue(any("finite vec2 values" in error for error in errors))

    def test_v02_rejects_enabled_constraint_with_unpaired_outline_anchor(self):
        doc=fixture("wingfoil-board-0.1.json"); doc["schema_version"]="0.2.0"
        anchors=doc["curves"][0]["anchors"]
        doc["mirror_constraints"]=[{"id":"mc","curve_id":"curve-outline","enabled":True,"revision":0,
          "axis":{"type":"board_centerline_y0"},"centerline_anchor_ids":[],
          "anchor_pairs":[{"id":"p","left_anchor_id":anchors[0]["id"],"right_anchor_id":anchors[-1]["id"]}]}]
        self.assertTrue(any("unpaired outline anchors" in e for e in validate_document(doc)))

    def test_v02_rejects_duplicate_constraints_for_same_outline(self):
        doc=fixture("wingfoil-board-0.1.json"); doc["schema_version"]="0.2.0"
        constraint={"id":"mc-1","curve_id":"curve-outline","enabled":False,"revision":0,
          "axis":{"type":"board_centerline_y0"},"centerline_anchor_ids":[],"anchor_pairs":[]}
        duplicate=copy.deepcopy(constraint); duplicate["id"]="mc-2"
        doc["mirror_constraints"]=[constraint,duplicate]
        self.assertTrue(any("duplicate constraint for outline curve" in e for e in validate_document(doc)))

    def test_v02_mirror_constraint_must_target_board_outline(self):
        doc=fixture("wingfoil-board-0.1.json")
        doc["schema_version"]="0.2.0"
        original=next(c for c in doc["curves"] if c["id"]==doc["board"]["outline_curve_id"])
        decoy=copy.deepcopy(original)
        decoy["id"]="decoy-outline"
        for index, anchor in enumerate(decoy["anchors"]):
            anchor["id"]=f"decoy-anchor-{index}"
        doc["curves"].append(decoy)
        doc["mirror_constraints"]=[{"id":"decoy-mirror","curve_id":"decoy-outline","enabled":False,"revision":0,
          "axis":{"type":"board_centerline_y0"},"centerline_anchor_ids":[],"anchor_pairs":[]}]
        errors=validate_document(doc)
        self.assertTrue(any("board's outline_curve_id" in error for error in errors),errors)

    def test_v02_rejects_missing_partner_reference(self):
        doc=fixture("wingfoil-board-0.1.json"); doc["schema_version"]="0.2.0"
        doc["mirror_constraints"]=[{"id":"mc","curve_id":"curve-outline","enabled":True,"revision":0,
          "axis":{"type":"board_centerline_y0"},"centerline_anchor_ids":[],"anchor_pairs":[{"id":"p","left_anchor_id":"curve-outline-a0","right_anchor_id":"absent"}]}]
        self.assertTrue(any("missing or stale anchor reference" in e for e in validate_document(doc)))

    def test_v02_rejects_wrong_axis_and_bad_reflection(self):
        doc=fixture("wingfoil-board-0.1.json"); doc["schema_version"]="0.2.0"
        a,b=doc["curves"][0]["anchors"][:2]
        doc["mirror_constraints"]=[{"id":"mc","curve_id":"curve-outline","enabled":True,"revision":0,
          "axis":{"type":"wrong_axis"},"centerline_anchor_ids":[],"anchor_pairs":[{"id":"p","left_anchor_id":a["id"],"right_anchor_id":b["id"]}]}]
        errs=validate_document(doc)
        self.assertTrue(any("axis must be board_centerline_y0" in e for e in errs))
        self.assertTrue(any("reflection residual" in e for e in errs))

    def test_v01_documents_remain_supported_and_unchanged(self):
        doc=fixture("surfboard-0.1.json")
        loaded=loads_document(dumps_document(doc))
        self.assertEqual(loaded,doc)
        self.assertEqual(validate_document(loaded),[])


    def test_v01_migration_infers_unique_mirror_pairs_and_is_deterministic(self):
        from src.domain.shape_document import migrate_document_0_1_to_0_2
        doc=fixture("surfboard-0.1.json")
        outline=next(c for c in doc["curves"] if c["id"]==doc["board"]["outline_curve_id"])
        points=[[-100,-20],[100,-20],[100,20],[-100,20]]
        outline["anchors"]=[{"id":f"legacy-outline-{i}","position":p,"incoming_handle":p[:],"outgoing_handle":p[:],"continuity":"corner"} for i,p in enumerate(points)]
        one=migrate_document_0_1_to_0_2(doc)
        two=migrate_document_0_1_to_0_2(doc)
        self.assertEqual(one["schema_version"],"0.2.0")
        self.assertEqual(one["mirror_constraints"],two["mirror_constraints"])
        self.assertEqual(len(one["mirror_constraints"]),1)
        self.assertEqual(len(one["mirror_constraints"][0]["anchor_pairs"]),2)
        self.assertEqual(validate_document(one),[])

    def test_v01_migration_leaves_ambiguous_or_asymmetric_outline_unconstrained(self):
        from src.domain.shape_document import migrate_document_0_1_to_0_2
        doc=fixture("surfboard-0.1.json")
        outline=next(c for c in doc["curves"] if c["id"]==doc["board"]["outline_curve_id"])
        points=[[-100,-20],[100,-20],[100,20.2],[-100,20]]
        outline["anchors"]=[{"id":f"legacy-outline-{i}","position":p,"incoming_handle":p[:],"outgoing_handle":p[:],"continuity":"corner"} for i,p in enumerate(points)]
        migrated=migrate_document_0_1_to_0_2(doc,residual_tolerance_mm=0.01)
        self.assertEqual(migrated["mirror_constraints"],[])
        self.assertTrue(any(x["code"]=="MIRROR_NOT_INFERRED" for x in migrated["derived"]["validation"]))
        self.assertEqual(migrated["curves"],doc["curves"])

    def test_v02_rejects_duplicate_and_reused_pair_ids(self):
        doc=fixture("wingfoil-board-0.1.json"); doc["schema_version"]="0.2.0"
        anchors=doc["curves"][0]["anchors"]
        doc["mirror_constraints"]=[{"id":"mc","curve_id":"curve-outline","enabled":False,"revision":0,
          "axis":{"type":"board_centerline_y0"},"centerline_anchor_ids":[],
          "anchor_pairs":[{"id":"same","left_anchor_id":anchors[0]["id"],"right_anchor_id":anchors[-1]["id"]},
                          {"id":"same","left_anchor_id":anchors[0]["id"],"right_anchor_id":anchors[-1]["id"]}]}]
        errs=validate_document(doc)
        self.assertTrue(any("duplicate semantic id" in e for e in errs))
        self.assertTrue(any("anchor" in e and "reused" in e for e in errs))


    def test_v01_migration_preserves_centerline_anchors_as_explicit_constraints(self):
        from src.domain.shape_document import migrate_document_0_1_to_0_2
        doc=fixture("surfboard-0.1.json")
        outline=next(c for c in doc["curves"] if c["id"]==doc["board"]["outline_curve_id"])
        points=[[0,0],[100,-20],[200,0],[100,20]]
        outline["anchors"]=[
            {"id":f"centerline-outline-{i}","position":p,"incoming_handle":p[:],
             "outgoing_handle":p[:],"continuity":"corner"}
            for i,p in enumerate(points)
        ]
        migrated=migrate_document_0_1_to_0_2(doc)
        constraint=migrated["mirror_constraints"][0]
        self.assertEqual(set(constraint["centerline_anchor_ids"]),
                         {"centerline-outline-0","centerline-outline-2"})
        self.assertEqual(len(constraint["anchor_pairs"]),1)
        self.assertEqual(validate_document(migrated),[])

    def test_v01_migration_rejects_non_unique_near_duplicate_mirror_candidates(self):
        from src.domain.shape_document import migrate_document_0_1_to_0_2
        doc=fixture("surfboard-0.1.json")
        outline=next(c for c in doc["curves"] if c["id"]==doc["board"]["outline_curve_id"])
        # The lower-left anchor has two distinct upper-right candidates within 0.01 mm.
        # The polygon remains non-degenerate; migration must not guess which one is its partner.
        points=[[-100,-20],[100,-20],[100,20],[99.995,20.001],[-100,20]]
        original=[
            {"id":f"ambiguous-outline-{i}","position":p,"incoming_handle":p[:],
             "outgoing_handle":p[:],"continuity":"corner"}
            for i,p in enumerate(points)
        ]
        outline["anchors"]=copy.deepcopy(original)
        migrated=migrate_document_0_1_to_0_2(doc,residual_tolerance_mm=0.01)
        self.assertEqual(migrated["mirror_constraints"],[])
        self.assertEqual(migrated["curves"],doc["curves"])
        self.assertTrue(any(item["code"]=="MIRROR_NOT_INFERRED"
                            for item in migrated["derived"]["validation"]))


    def test_v02_malformed_centerline_anchor_vectors_are_rejected_without_crashing(self):
        doc=fixture("wingfoil-board-0.1.json")
        doc["schema_version"]="0.2.0"
        anchors=doc["curves"][0]["anchors"]
        anchors[0]["position"]=[0.0,0.0]
        anchors[0]["incoming_handle"]=[-1.0,0.0]
        anchors[0].pop("outgoing_handle")
        doc["mirror_constraints"]=[{"id":"mc-centerline","curve_id":"curve-outline","enabled":True,"revision":0,
          "axis":{"type":"board_centerline_y0"},"centerline_anchor_ids":[anchors[0]["id"]],
          "anchor_pairs":[{"id":"pair-centerline","left_anchor_id":anchors[1]["id"],"right_anchor_id":anchors[-1]["id"]}]}]
        errors=validate_document(doc)
        self.assertTrue(any("centreline anchor" in error and "finite vec2" in error for error in errors))


    def test_v02_rejects_stale_pair_reference_even_when_constraint_disabled(self):
        doc=fixture("wingfoil-board-0.1.json"); doc["schema_version"]="0.2.0"
        anchors=doc["curves"][0]["anchors"]
        doc["mirror_constraints"]=[{"id":"mc-disabled","curve_id":"curve-outline","enabled":False,"revision":0,
          "axis":{"type":"board_centerline_y0"},"centerline_anchor_ids":[],
          "anchor_pairs":[{"id":"pair-disabled","left_anchor_id":anchors[0]["id"],"right_anchor_id":"deleted-anchor"}]}]
        errors=validate_document(doc)
        self.assertTrue(any("missing or stale anchor reference deleted-anchor" in e for e in errors),errors)


    def test_v02_rejects_boolean_mirror_coordinates_without_jsonschema(self):
        doc=fixture("wingfoil-board-0.1.json")
        doc["schema_version"]="0.2.0"
        anchors=doc["curves"][0]["anchors"]
        left,right=anchors[0],anchors[-1]
        right["position"]=[left["position"][0],-left["position"][1]]
        right["incoming_handle"]=[left["outgoing_handle"][0],-left["outgoing_handle"][1]]
        right["outgoing_handle"]=[left["incoming_handle"][0],-left["incoming_handle"][1]]
        left["position"][0]=True
        doc["mirror_constraints"]=[{
            "id":"mirror-bool","curve_id":"curve-outline","enabled":True,"revision":0,
            "axis":{"type":"board_centerline_y0"},"centerline_anchor_ids":[],
            "anchor_pairs":[{"id":"pair-bool","left_anchor_id":left["id"],"right_anchor_id":right["id"]}]
        }]
        errors=validate_document(doc,use_json_schema=False)
        self.assertTrue(any("finite vec2 values" in error for error in errors),errors)


    def test_v02_mirror_pair_id_cannot_collide_with_later_feature_entity(self):
        doc=fixture("wingfoil-board-0.1.json")
        doc["schema_version"]="0.2.0"
        anchors=doc["curves"][0]["anchors"]
        pair_id="shared-semantic-id"
        doc["mirror_constraints"]=[{
            "id":"mirror-global-id-check",
            "curve_id":"curve-outline",
            "enabled":False,
            "revision":0,
            "axis":{"type":"board_centerline_y0"},
            "centerline_anchor_ids":[],
            "anchor_pairs":[{
                "id":pair_id,
                "left_anchor_id":anchors[0]["id"],
                "right_anchor_id":anchors[-1]["id"]
            }]
        }]
        doc["feature_graph"]["nodes"]=[{
            "id":pair_id,
            "type":"custom",
            "inputs":[],
            "outputs":[],
            "parameters":{},
            "revision":0,
            "enabled":True
        }]
        errors=validate_document(doc)
        self.assertTrue(
            any("duplicate semantic id 'shared-semantic-id'" in error for error in errors),
            errors
        )


if __name__ == "__main__":
    unittest.main()