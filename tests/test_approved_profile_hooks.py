"""Approved profile extension hooks, isolated from real services."""
import copy
import unittest
from newGeYi.config import DEFAULT_CONFIG
from newGeYi.panel_helpers import validate_patch,PanelError
from newGeYi.relationship.stages import stage_up_cue,STAGE_UP_CUES
from newGeYi.memory.immersion import clause_for,IMMERSION_CLAUSE

class ApprovedProfileHooksTest(unittest.TestCase):
    def test_stage_cue_override_and_default(self):
        cues=['','认识后的提示','朋友后的提示','亲近后的提示','心动后的提示','特别的人提示']
        self.assertEqual(stage_up_cue(2,{'relationship_stage_up_cues':cues}),cues[2])
        self.assertEqual(stage_up_cue(2,{'relationship_stage_up_cues':['bad']}),STAGE_UP_CUES[2])
        self.assertEqual(stage_up_cue(2,{}),STAGE_UP_CUES[2])

    def test_immersion_explicit_prose_keeps_default_fallback(self):
        self.assertEqual(clause_for({'immersion_clause':'明确的伊菈活动范围'}),'明确的伊菈活动范围')
        self.assertEqual(clause_for({'immersion_clause':''}),IMMERSION_CLAUSE)

    def test_stage_cue_wrong_length_is_rejected(self):
        with self.assertRaises(PanelError):
            validate_patch({'relationship_stage_up_cues':['only one']},copy.deepcopy(DEFAULT_CONFIG))

if __name__=='__main__':
    unittest.main()
