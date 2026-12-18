# SpineBench run sb1118_mskB

Model versions: {'msk_params': 'b33a89c3566a', 'fe_params': '3589733c9e46', 'git': 'b52090c'}

| card | units | answered | passed | score | rejected | flagged | s |
|---|---|---|---|---|---|---|---|
| lumbar_idp_invivo | 36 | 30 | 18 | 0.50 | 0 | 0 | 467 |
| implant_loads_invivo | 30 | 13 | 1 | 0.03 | 0 | 0 | 552 |
| emg_load_holding | 100 | 88 | 12 | 0.12 | 0 | 0 | 474 |

**Overall:** 31/628 units passed; mean card score 0.041 (unanswered units count as failed).

## Main reasons for unanswered units
- **lumbar_idp_invivo**: 3 x sitting with an external support (backrest/armrest/hands): support not modelled; 1 x squat posture without a trunk angle; 1 x maximal sitting flexion without an angle; 1 x prone on elbows: arm support not modelled
- **implant_loads_invivo**: 7 x dynamic or ground-supported activity: not a static trunk-only posture; 7 x fixator bending moment: the model's joints carry no bending moment (spherical joints); a f; 3 x sitting with an external support (backrest/armrest/hands): support not modelled
- **emg_load_holding**: 12 x asymmetric (turned) load position: lateral reach not modelled
