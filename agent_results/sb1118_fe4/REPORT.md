# SpineBench run sb1118_fe4

Model versions: {'msk_params': 'b33a89c3566a', 'fe_params': '3589733c9e46', 'git': 'e09726e'}

| card | units | answered | passed | score | rejected | flagged | s |
|---|---|---|---|---|---|---|---|
| lumbar_rom | 16 | 11 | 4 | 0.25 | 0 | 0 | 2703 |
| thoracic_rom | 25 | 8 | 0 | 0.00 | 0 | 0 | 2759 |
| lumbar_resection | 10 | 8 | 6 | 0.60 | 0 | 0 | 1 |
| thoracic_resection | 33 | 7 | 4 | 0.12 | 0 | 0 | 1 |
| idp_invitro | 30 | 19 | 5 | 0.17 | 0 | 0 | 1 |
| facet_forces | 22 | 16 | 0 | 0.00 | 1 | 0 | 3001 |
| segment_stiffness | 26 | 23 | 4 | 0.15 | 0 | 0 | 5 |
| annulus_tissue | 7 | 7 | 2 | 0.29 | 0 | 0 | 2 |
| ligament_tissue | 14 | 0 | 0 | 0.00 | 0 | 0 | 1 |
| ribcage_tissue | 22 | 0 | 0 | 0.00 | 0 | 0 | 1 |

**Overall:** 25/628 units passed; mean card score 0.099 (unanswered units count as failed).

## Main reasons for unanswered units
- **lumbar_rom**: 5 x FEBio run failed: not run: specimen of 5 segments (> 4): long runs skipped in this run (L1
- **thoracic_rom**: 15 x rib cage intact: the FE model has no ribs, sternum or costovertebral joints [rom_total/T1-; 1 x FEBio run failed: not run: specimen of 16 segments (> 4): long runs skipped in this run (L; 1 x rib cage intact: the FE model has no ribs, sternum or costovertebral joints [rom_segmental
- **lumbar_resection**: 2 x nucleus removal (nucleotomy) needs the nucleus mesh changed: not expressible on the existi
- **thoracic_resection**: 20 x % of intact needs the intact rib-cage specimen (the model has no rib cage) [rom_pct/flexio; 2 x % of intact needs the intact rib-cage specimen (the model has no rib cage) [rom_pct/left+r; 1 x nucleus removal (nucleotomy) needs the nucleus mesh changed: not expressible on the existi; 1 x % of intact needs the intact rib-cage specimen (the model has no rib cage) [rom_pct/T1-T12; 1 x % of intact needs the intact rib-cage specimen (the model has no rib cage) [rom_pct/T1-T2/; 1 x % of intact needs the intact rib-cage specimen (the model has no rib cage) [rom_pct/T1-T4/
- **idp_invitro**: 5 x FEBio run failed: AxisError(1, 1, None) [idp/T1-T12 FSUs]; 2 x FEBio run failed: not run: specimen of 11 segments (> 4): long runs skipped in this run (L; 1 x rib cage intact: the FE model has no ribs [idp/T4-T5, idp/T8-T9, idp_load_slope/T4-T5, idp; 1 x imposed posture (rotation-controlled) with fused levels: not mapped [idp/upright/L3-L4, id; 1 x nucleus removal (nucleotomy) needs the nucleus mesh changed [idp_rel/T12-L5 ACUs]; 1 x rib cage intact: the FE model has no ribs [idp_moment_slope/flexion/T4-T5, idp_moment_slop
- **facet_forces**: 2 x measured after creep (hours under load): the model has no creep (hyperelastic, no viscoela; 1 x pelvic obliquity (tilted sacrum): not mapped [facet_force/sacrum tilted 5 deg left (pelvic; 1 x FEBio run failed: not run: specimen of 6 segments (> 4): long runs skipped in this run (L1; 1 x nucleotomy needs the nucleus mesh changed [facet_share/extension 5 deg, facet_share/flexio; 1 x facet_share: [-4.32546] outside the physical bounds [0.0, 100.0]
- **segment_stiffness**: 2 x FEBio run failed: not run: specimen of 5 segments (> 4): long runs skipped in this run (L1; 1 x FEBio run failed: AxisError(1, 1, None) [k_lin/lateral shear, positive direction, k_lin/la
- **annulus_tissue**: 
- **ligament_tissue**: 13 x outputs [('stress', 'MPa')]: nominal stress F/A0 needs the ligament's undeformed cross-sec; 1 x outputs [('rupture_stress', 'MPa')]: nominal stress F/A0 needs the ligament's undeformed c
- **ribcage_tissue**: 1 x Costal cartilage (ribs 2-6): bending, tension and torsion moduli (Gradischar 2022): the Sp; 1 x Costal cartilage, unconfined compression to failure: modulus and strength: the SpineTwin F; 1 x Costal cartilage, spherical indentation: modulus at 3 depths: the SpineTwin FE model has n; 1 x Rib segment (ribs 7-8), three-point bending to failure: the SpineTwin FE model has no rib ; 1 x Whole rib, pinned-pinned end-to-end compression to fracture: the SpineTwin FE model has no; 1 x Rib segment, three-point bending (101.6 mm span): modulus and failure stress: the SpineTwi
