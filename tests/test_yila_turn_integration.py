"""Offline integration regressions for retained Yila behavior."""
from dataclasses import replace
import unittest
from newGeYi.tests.test_private_turns import PrivateTurnsTest, make_private_msg

class YilaTurnIntegrationTest(PrivateTurnsTest):
    def test_yila_name_routes_direct_invitation(self):
        self.rt.config['private_companion_mode']='focused'
        self.rt.router.route(make_private_msg(self.uid,'伊菈在吗'))
        self.assertTrue(self.submit_event.wait(1.0))
        self.assertEqual(len(self.submitted),1)

    def test_named_dialogue_continues_without_repeating_name(self):
        self.rt.config['private_trigger_only']=True
        self.rt.config['triggers']=['伊菈']
        self.rt.router.route(make_private_msg(self.uid,'伊菈在吗'))
        self.assertTrue(self.submit_event.wait(1.0))
        self.submitted.clear()
        self.submit_event.clear()
        self.rt.router.route(make_private_msg(self.uid,'我今天买了杯咖啡，路上风挺大'))
        self.assertTrue(self.submit_event.wait(1.0))
        self.assertEqual(len(self.submitted),1)

    def test_merged_turn_keeps_all_evidence_and_received_at(self):
        m1=replace(make_private_msg(self.uid,'今天加班到很晚',seq=1),received_at=10,history_pre_recorded=True,memory_record_id=101)
        m2=replace(make_private_msg(self.uid,'现在好累，想聊聊',seq=2),received_at=20,history_pre_recorded=True,memory_record_id=102)
        self.rt._flush_private_turn([m1,m2])
        submitted,kind=self.submitted[-1]
        self.assertEqual(submitted.text,'今天加班到很晚\n现在好累，想聊聊')
        self.assertEqual(submitted.coalesced_messages,(m1,m2))
        self.assertEqual(submitted.received_at,10)
        self.assertTrue(submitted.history_pre_recorded)
        self.assertEqual(kind,'passive')

if __name__=='__main__':
    unittest.main()
