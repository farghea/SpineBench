# SpineBench run sb1120_t11fix

Model versions: {'msk_params': 'b33a89c3566a', 'fe_params': '3589733c9e46', 'git': 'e09726e'}

| card | units | answered | passed | score | rejected | flagged | s |
|---|---|---|---|---|---|---|---|
| thoracic_rom | 25 | 8 | 1 | 0.04 | 0 | 0 | 1529 |
| idp_invitro | 30 | 22 | 7 | 0.23 | 0 | 0 | 1 |
| facet_forces | 22 | 17 | 1 | 0.05 | 1 | 0 | 1 |
| segment_stiffness | 26 | 26 | 4 | 0.15 | 0 | 0 | 337 |

**Overall:** 13/628 units passed; mean card score 0.030 (unanswered units count as failed).

## Main reasons for unanswered units
- **thoracic_rom**: 15 x rib cage intact: the FE model has no ribs, sternum or costovertebral joints [rom_total/T1-; 1 x FEBio run failed: not run: specimen of 16 segments (> 6): long runs skipped in this run (L; 1 x rib cage intact: the FE model has no ribs, sternum or costovertebral joints [rom_segmental
- **idp_invitro**: 2 x dropped idp: 3 point(s) outside [0.0, 5.0]; 2 x FEBio run failed: not run: specimen of 11 segments (> 6): long runs skipped in this run (L; 1 x rib cage intact: the FE model has no ribs [idp/T4-T5, idp/T8-T9, idp_load_slope/T4-T5, idp; 1 x imposed posture (rotation-controlled) with fused levels: not mapped [idp/upright/L3-L4, id; 1 x nucleus removal (nucleotomy) needs the nucleus mesh changed [idp_rel/T12-L5 ACUs]; 1 x rib cage intact: the FE model has no ribs [idp_moment_slope/flexion/T4-T5, idp_moment_slop
- **facet_forces**: 2 x measured after creep (hours under load): the model has no creep (hyperelastic, no viscoela; 1 x pelvic obliquity (tilted sacrum): not mapped [facet_force/sacrum tilted 5 deg left (pelvic; 1 x nucleotomy needs the nucleus mesh changed [facet_share/extension 5 deg, facet_share/flexio; 1 x facet_share: [-4.32546] outside the physical bounds [0.0, 100.0]
- **segment_stiffness**: 
