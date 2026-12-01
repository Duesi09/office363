import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "src-tauri" / "resources" / "msi-register.py"


class MsiRegisterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="office363_msi_test_"))
        self.drive_c = self.tmp / "pfx" / "drive_c"
        self.integ = self.drive_c / "Program Files" / "Microsoft Office" / "root" / "Integration"
        self.integ.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _touch(self, rel_path: str):
        p = self.drive_c / rel_path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"")

    def _run(self):
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), str(self.tmp)],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_missing_manifests_succeeds_with_zero_products(self):
        res = self._run()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("products=0 components=0 published=0", res.stderr)
        self.assertTrue(res.stdout.startswith("REGEDIT4"))

    def test_standard_self_closing_and_standalone_publish_components(self):
        self._touch("Program Files/Microsoft Office/root/Office16/PROOF/MSSP7GE.DLL")
        self._touch("Program Files/Microsoft Office/root/Office16/PROOF/MSSP7EN.DLL")
        self._touch("Program Files/Microsoft Office/root/Office16/PROOF/THES.DLL")

        xml = """<Package ProductCode="{90160000-001F-0407-1000-0000000FF1CE}">
  <Feature Parent="" FeatureId="OfficeMSProof6">
    <Component ComponentId="{11111111-2222-3333-4444-555555555555}" />
    <Component ComponentId="{22222222-3333-4444-5555-666666666666}" />
    <Component ComponentId="{44444444-5555-6666-7777-888888888888}" />
  </Feature>
  <Component KeyPath="%SFT_PROGRAM_FILES_X64%\\Microsoft Office\\Office16\\PROOF\\MSSP7GE.DLL" ComponentId="{11111111-2222-3333-4444-555555555555}">
    <PublishComponent Feature="OfficeMSProof6" AppData="MSSP7GE.DLL" Qualifier="1031" PublishComponentId="{AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE}" />
  </Component>
  <Component ComponentId="{22222222-3333-4444-5555-666666666666}" KeyPath="%SFT_PROGRAM_FILES_X64%\\Microsoft Office\\Office16\\PROOF\\MSSP7EN.DLL" />
  <Component ComponentId="{33333333-4444-5555-6666-777777777777}" KeyPath="%SFT_PROGRAM_FILES_X64%\\Microsoft Office\\Office16\\MISSING.DLL" />
  <PublishComponent PublishComponentId="{BBBBBBBB-CCCC-DDDD-EEEE-FFFFFFFFFFFF}" Qualifier="2055" AppData="THES.DLL" ComponentId="{44444444-5555-6666-7777-888888888888}" Feature="OfficeMSProof6" KeyFile="%SFT_PROGRAM_FILES_X64%\\Microsoft Office\\Office16\\PROOF\\THES.DLL" />
</Package>
"""
        (self.integ / "C2RManifest.Proof.xml").write_bytes(xml.encode("utf-16"))
        res = self._run()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("products=1 components=3 published=2", res.stderr)
        # Squashed GUID for {90160000-001F-0407-1000-0000000FF1CE}
        self.assertIn("00006109F10070400100000000F01FEC", res.stdout)
        # Self-closing component registered, missing component excluded
        self.assertIn("MSSP7EN.DLL", res.stdout)
        self.assertNotIn("MISSING.DLL", res.stdout)
        self.assertIn('"1031"=hex(7):', res.stdout)
        self.assertIn('"2055"=hex(7):', res.stdout)

    def test_non_ascii_appdata_does_not_crash(self):
        self._touch("Program Files/Microsoft Office/root/Office16/PROOF/MSSP7GE.DLL")
        xml = """<Package ProductCode="{90160000-001F-0407-1000-0000000FF1CE}">
  <Feature FeatureId="OfficeMSProof6" Parent="">
    <Component ComponentId="{11111111-2222-3333-4444-555555555555}" />
  </Feature>
  <Component ComponentId="{11111111-2222-3333-4444-555555555555}" KeyPath="%SFT_PROGRAM_FILES_X64%\\Microsoft Office\\Office16\\PROOF\\MSSP7GE.DLL">
    <PublishComponent PublishComponentId="{AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE}" Qualifier="1031" AppData="Wörterbuch" Feature="OfficeMSProof6" />
  </Component>
</Package>
"""
        (self.integ / "C2RManifest.Proof.xml").write_text(xml, encoding="utf-8")
        res = self._run()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("products=1 components=1 published=1", res.stderr)
        # 'ö' is 0xf6 in cp1252
        self.assertIn(",f6,", res.stdout)

    def test_multiple_manifests_and_deduplication(self):
        self._touch("Program Files/Microsoft Office/root/Office16/PROOF/MSSP7GE.DLL")
        self._touch("Program Files/Microsoft Office/root/Office16/PROOF/MSSP7EN.DLL")
        xml_de = """<Package ProductCode="{90160000-001F-0407-1000-0000000FF1CE}">
  <Feature FeatureId="OfficeMSProof6" Parent="">
    <Component ComponentId="{11111111-2222-3333-4444-555555555555}" />
  </Feature>
  <Component ComponentId="{11111111-2222-3333-4444-555555555555}" KeyPath="%SFT_PROGRAM_FILES_X64%\\Microsoft Office\\Office16\\PROOF\\MSSP7GE.DLL">
    <PublishComponent PublishComponentId="{AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE}" Qualifier="1031" AppData="MSSP7GE.DLL" Feature="OfficeMSProof6" />
    <PublishComponent PublishComponentId="{AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE}" Qualifier="1031" AppData="MSSP7GE.DLL" Feature="OfficeMSProof6" />
  </Component>
</Package>
"""
        xml_en = """<Package ProductCode="{90160000-001F-0409-1000-0000000FF1CE}">
  <Feature FeatureId="OfficeMSProof6" Parent="">
    <Component ComponentId="{22222222-3333-4444-5555-666666666666}" />
  </Feature>
  <Component ComponentId="{22222222-3333-4444-5555-666666666666}" KeyPath="%SFT_PROGRAM_FILES_X64%\\Microsoft Office\\Office16\\PROOF\\MSSP7EN.DLL">
    <PublishComponent PublishComponentId="{AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE}" Qualifier="1033" AppData="MSSP7EN.DLL" Feature="OfficeMSProof6" />
  </Component>
</Package>
"""
        (self.integ / "C2RManifest.Proof.de-de.xml").write_text(xml_de, encoding="utf-8")
        (self.integ / "C2RManifest.Proof.en-us.xml").write_text(xml_en, encoding="utf-8")
        res = self._run()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("products=2 components=2 published=2", res.stderr)
        # Ensure duplicate 1031 descriptor was emitted only once (ends with 00,00 after single descriptor)
        line_1031 = [l for l in res.stdout.splitlines() if l.startswith('"1031"=hex(7):')][0]
        raw_bytes = bytes(int(h, 16) for h in line_1031.split(":", 1)[1].split(","))
        items = [x for x in raw_bytes.decode("cp1252").split("\0") if x]
        self.assertEqual(len(items), 1)


if __name__ == "__main__":
    unittest.main()
