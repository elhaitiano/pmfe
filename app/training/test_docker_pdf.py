from unittest.mock import patch,MagicMock
from django.test import SimpleTestCase
from . import formation_survey_sheet_pdf as renderer

class PortablePDFTests(SimpleTestCase):
    def exercise(self,platform,channel=None):
        manager=MagicMock();browser=manager.return_value.__enter__.return_value.chromium.launch.return_value
        browser.new_page.return_value.pdf.return_value=b'%PDF-test'
        env={} if channel is None else {'PMF_PDF_BROWSER_CHANNEL':channel}
        with patch('playwright.sync_api.sync_playwright',manager),patch.object(renderer,'html',return_value='<html></html>'),patch.object(renderer.sys,'platform',platform),patch.dict(renderer.os.environ,env,clear=True):
            self.assertEqual(renderer.render(b'workbook'),b'%PDF-test')
        browser.close.assert_called_once()
        return manager.return_value.__enter__.return_value.chromium.launch.call_args.kwargs
    def test_linux_uses_packaged_headless_chromium(self):self.assertEqual(self.exercise('linux'),{'headless':True})
    def test_windows_keeps_edge(self):self.assertEqual(self.exercise('win32'),{'headless':True,'channel':'msedge'})
    def test_operator_may_select_browser_channel(self):self.assertEqual(self.exercise('linux','chromium'),{'headless':True,'channel':'chromium'})
