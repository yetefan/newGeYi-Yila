"""Commands keep report transport separate from semantic menu text."""
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch
from newGeYi.routing.commands import CommandRouter
from newGeYi.models import IncomingMessage,SessionKey

class ReportDispatchTest(unittest.TestCase):
    def setUp(self):
        self.sent=[]
        self.runtime=types.SimpleNamespace(reply=lambda msg,text:self.sent.append(text))
        self.router=CommandRouter(self.runtime)
        self.msg=IncomingMessage(SessionKey('bot','qq','onebot','private',target_id='1'),'m','1','用户','伊菈渠道','伊菈渠道',False,False,None,None)
    def test_long_channel_report_sends_all_pages_without_text(self):
        with tempfile.TemporaryDirectory() as folder:
            first=Path(folder)/'report-01.png'
            second=Path(folder)/'report-02.png'
            first.write_bytes(b'fake')
            second.write_bytes(b'fake')
            with patch('newGeYi.presentation.report_card.render_reports',return_value=[str(first),str(second)]):
                self.router.reply_card(self.msg,'【渠道】\n'+('\n'.join('渠道'+str(i) for i in range(100))))
        self.assertEqual(len(self.sent),2)
        self.assertTrue(all(text.startswith('[CQ:image,') for text in self.sent))
        self.assertIn('report-01.png',self.sent[0])
        self.assertIn('report-02.png',self.sent[1])
    def test_render_failure_returns_complete_original(self):
        body='【渠道】\n'+('\n'.join('渠道'+str(i) for i in range(100)))
        with patch('newGeYi.presentation.report_card.render_reports',return_value=[]):
            self.router.reply_card(self.msg,body)
        self.assertEqual(self.sent,[body])
    def test_memory_is_one_long_image(self):
        from newGeYi.presentation.report_card import render_reports
        from PIL import Image
        with tempfile.TemporaryDirectory() as folder:
            body='【伊菈的小本本 · 记忆档案】\n'+'\n'.join(f'{i}. 记忆内容' for i in range(80))
            paths=render_reports(body,Path(folder)/'memory.png')
            self.assertEqual(len(paths),1)
            with Image.open(paths[0]) as im:
                self.assertGreater(im.height,3200)

    def test_short_reply_stays_text(self):
        with patch('newGeYi.presentation.report_card.render_reports',side_effect=AssertionError('short')):
            self.router.reply_card(self.msg,'设置好了')
        self.assertEqual(self.sent,['设置好了'])

if __name__=='__main__':
    unittest.main()
