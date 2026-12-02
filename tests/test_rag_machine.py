import tempfile
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts import rag_machine


class MachineSetupTests(unittest.TestCase):
    def test_setup_preserves_configured_model_by_default(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / ".env").write_text("COBOL_RAG_LLM_MODEL=qwen3.6:35b\n")
            with patch.object(rag_machine, "ROOT", root):
                self.assertEqual(rag_machine.model_default(), "qwen3.6:35b")

    def test_preflight_does_not_run_docker_or_import(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            inputs = root / "inputs" / "A"
            inputs.mkdir(parents=True)
            for filename in ("A.CBL", "A_RESULT.TXT", "A_CONTROLFLOW.JSON"):
                (inputs / filename).write_text("test")
            copybooks = root / "copybooks"
            copybooks.mkdir()
            (copybooks / "A.CPY").write_text("copy")
            args = SimpleNamespace(programs_dir=inputs.parent, copybooks_dir=copybooks,
                                   supplemental_dir=None, jcl_dir=None, preflight_only=True)
            with patch.object(rag_machine, "check_docker", side_effect=AssertionError("Docker called")), \
                 patch.object(rag_machine, "install_inputs", side_effect=AssertionError("Imported")):
                rag_machine._setup(args)

    def test_supplemental_tree_preserves_organized_version_and_finds_jcl(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            primary = root / "organized" / "A"
            primary.mkdir(parents=True)
            (primary / "A.CBL").write_text("ORIGINAL")
            supplemental = root / "supplemental"
            (supplemental / "ted" / "cics").mkdir(parents=True)
            (supplemental / "ted" / "batch").mkdir(parents=True)
            (supplemental / "jcl-main").mkdir()
            (supplemental / "ted" / "cics" / "A.CBL").write_text("DIFFERENT")
            (supplemental / "ted" / "batch" / "B.CBL").write_text("NEW")
            (supplemental / "jcl-main" / "JOB1.JCL").write_text("//RUN EXEC PGM=B\n")
            inventory, added, jcl = rag_machine.inspect_supplemental(supplemental, [
                rag_machine.ProgramInput("A", primary / "A.CBL", primary / "A_result.txt",
                                         primary / "A_controlflow.json")])
            statuses = {row["program"]: row["status"] for row in inventory["programs"]}
            self.assertEqual(statuses, {"A": "conflicting_version", "B": "missing_analysis_inputs"})
            self.assertEqual(added, [])
            self.assertEqual(jcl, supplemental / "jcl-main")
            self.assertEqual((primary / "A.CBL").read_text(), "ORIGINAL")

    def test_supplemental_complete_program_can_be_added(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            folder = root / "batch" / "NEWPROG"
            folder.mkdir(parents=True)
            for name in ("NEWPROG.CBL", "NEWPROG_result.txt", "NEWPROG_controlflow.json"):
                (folder / name).write_text("input")
            inventory, added, jcl = rag_machine.inspect_supplemental(root, [])
            self.assertEqual(inventory["programs"][0]["status"], "additional_complete_program")
            self.assertEqual([item.name for item in added], ["NEWPROG"])
            self.assertIsNone(jcl)

    def test_switch_rag_branch_fetches_requested_branch_without_resetting(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "cobol-rag-platform"
            root.mkdir()
            (root.parent / "cobol-rag-pipeline").mkdir()
            commands = []
            with patch.object(rag_machine, "ROOT", root), \
                 patch.object(rag_machine, "require_tool"), \
                 patch.object(rag_machine.subprocess, "check_output", return_value=""), \
                 patch.object(rag_machine.subprocess, "run", return_value=SimpleNamespace(returncode=1)), \
                 patch.object(rag_machine, "run", side_effect=lambda command, **kw: commands.append(command)):
                rag_machine.switch_rag_branch("feature/batch-question-testing")
            branch = "feature/batch-question-testing"
            self.assertEqual(commands, [
                ["git", "fetch", "origin", branch],
                ["git", "switch", "--track", "-c", branch, f"origin/{branch}"],
                ["git", "merge", "--ff-only", f"origin/{branch}"],
            ])

    def test_start_mode_changes_only_the_profile_and_never_the_branch(self):
        events = []
        args = SimpleNamespace(ollama_url="http://localhost:11434", rag_mode="large")
        with patch.object(rag_machine, "check_docker"), \
             patch.object(rag_machine, "read_json", return_value={"version": "test"}), \
             patch.object(rag_machine, "switch_rag_branch", side_effect=AssertionError("--rag-mode moved the branch")), \
             patch.object(rag_machine, "update_env", side_effect=lambda values, **kw: events.append(("env", values))), \
             patch.object(rag_machine, "run", side_effect=lambda command, **kw: events.append(("run", command))), \
             patch.object(rag_machine, "wait_api", side_effect=lambda *a, **kw: events.append(("wait", kw))):
            rag_machine._start(args)
        self.assertEqual(events[0], ("env", {"COBOL_RAG_INVESTIGATION_PROFILE": "large",
                                             "COBOL_RAG_INVESTIGATION": "1"}))
        self.assertEqual(events[1][1][-1], "rag-api")
        self.assertEqual(events[2], ("wait", {"expected_profile": "large"}))

    def test_start_switches_branch_only_when_asked_explicitly(self):
        events = []
        args = SimpleNamespace(ollama_url="http://localhost:11434", rag_mode=None,
                               rag_branch="feature/batch-question-testing")
        with patch.object(rag_machine, "check_docker"), \
             patch.object(rag_machine, "read_json", return_value={"version": "test"}), \
             patch.object(rag_machine, "switch_rag_branch", side_effect=lambda branch: events.append(("switch", branch))), \
             patch.object(rag_machine, "update_env", side_effect=AssertionError("profile changed without --rag-mode")), \
             patch.object(rag_machine, "run", side_effect=lambda command, **kw: events.append(("run", command))), \
             patch.object(rag_machine, "wait_api", side_effect=lambda *a, **kw: events.append(("wait", kw))):
            rag_machine._start(args)
        self.assertEqual(events[0], ("switch", "feature/batch-question-testing"))
        self.assertEqual(events[1][1][-1], "rag-api")

    def test_model_default_falls_back_to_the_shared_default_not_a_hardware_guess(self):
        with tempfile.TemporaryDirectory() as temporary:
            with patch.object(rag_machine, "ROOT", Path(temporary)):
                self.assertEqual(rag_machine.model_default(), rag_machine.DEFAULT_LLM_MODEL)

    def test_setup_continues_after_individual_program_failures(self):
        programs = [rag_machine.ProgramInput(name, Path(name), Path(name), Path(name))
                    for name in ("GOOD1", "BAD1", "BAD2", "GOOD2")]
        calls = []

        def run(command, *, dry_run):
            action, name = command[-2:]
            calls.append((action, name))
            if (action, name) in {("doctor", "BAD1"), ("run", "BAD2")}:
                raise subprocess.CalledProcessError(1, command)

        with patch.object(rag_machine, "run", side_effect=run):
            succeeded, failed = rag_machine.process_programs(programs, dry_run=False)

        self.assertEqual(succeeded, ["GOOD1", "GOOD2"])
        self.assertEqual([(row["program"], row["stage"]) for row in failed],
                         [("BAD1", "doctor"), ("BAD2", "run")])
        self.assertEqual(calls, [("doctor", "GOOD1"), ("run", "GOOD1"),
                                 ("doctor", "BAD1"), ("doctor", "BAD2"),
                                 ("run", "BAD2"), ("doctor", "GOOD2"), ("run", "GOOD2")])

    def test_setup_starts_api_and_waits_for_successful_subset(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            inputs = root / "inputs"
            inputs.mkdir()
            copybooks = root / "copybooks"
            copybooks.mkdir()
            (copybooks / "X.CPY").write_text("copybook")
            programs = [rag_machine.ProgramInput(name, root / name, root / name, root / name)
                        for name in ("GOOD1", "BAD", "GOOD2")]
            args = SimpleNamespace(programs_dir=inputs, copybooks_dir=copybooks, jcl_dir=None,
                                   dry_run=False, skip_repo_update=True, skip_model_pull=True,
                                   ollama_url="http://localhost:11434", container_ollama_url=None,
                                   llm_model="test-llm", embedding_model="test-embedding",
                                   replace_inputs=True)
            commands = []

            def run(command, *, dry_run):
                commands.append(command)
                if command[-2:] == ["run", "BAD"]:
                    raise subprocess.CalledProcessError(1, command)

            with patch.object(rag_machine, "ROOT", root), \
                 patch.object(rag_machine, "discover_programs", return_value=(programs, [])), \
                 patch.object(rag_machine, "check_docker"), \
                 patch.object(rag_machine, "ensure_repositories"), \
                 patch.object(rag_machine, "install_inputs"), \
                 patch.object(rag_machine, "update_env"), \
                 patch.object(rag_machine, "run", side_effect=run), \
                 patch.object(rag_machine, "wait_api") as wait_api:
                rag_machine._setup(args)

            self.assertIn(["docker", "compose", "up", "-d", "--no-deps", "--force-recreate", "rag-api"], commands)
            wait_api.assert_called_once_with({"GOOD1", "GOOD2"})

    def test_failed_program_does_not_count_as_success(self):
        programs = [rag_machine.ProgramInput("BAD", Path("BAD"), Path("BAD"), Path("BAD"))]
        with patch.object(rag_machine, "run", side_effect=subprocess.CalledProcessError(1, ["docker"])) as run:
            succeeded, failed = rag_machine.process_programs(programs, dry_run=False)
        self.assertEqual(succeeded, [])
        self.assertEqual(len(failed), 1)
        self.assertEqual(run.call_count, 1)

    def test_discovery_skips_incomplete_programs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            good = root / "PDCBVC"
            good.mkdir()
            for name in ("PDCBVC.CBL", "PDCBVC_result.txt", "PDCBVC_controlflow.json"):
                (good / name).write_text("x")
            (root / "EMPTY").mkdir()
            found, skipped = rag_machine.discover_programs(root)
            self.assertEqual([item.name for item in found], ["PDCBVC"])
            self.assertIn("EMPTY", skipped[0])

    def test_import_preflight_does_not_partially_copy_on_manifest_conflict(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            platform_root = root / "cobol-rag-platform"
            platform_root.mkdir()
            manifest = platform_root / "programs" / "PDCBVC" / "program.toml"
            manifest.parent.mkdir(parents=True)
            manifest.write_text("old manifest")
            source_root = root / "bundle"
            source_root.mkdir()
            source = source_root / "PDCBVC.CBL"
            mapa = source_root / "PDCBVC_result.txt"
            controlflow = source_root / "PDCBVC_controlflow.json"
            for file in (source, mapa, controlflow):
                file.write_text("input")
            copybooks = root / "copybooks"
            copybooks.mkdir()
            (copybooks / "X.CPY").write_text("copybook")
            program = rag_machine.ProgramInput("PDCBVC", source, mapa, controlflow)
            with patch.object(rag_machine, "ROOT", platform_root):
                with self.assertRaisesRegex(RuntimeError, "Different manifest"):
                    rag_machine.install_inputs([program], copybooks, replace=False, dry_run=False)
            self.assertFalse((root / "control_flow" / "input" / "PDCBVC").exists())

    def test_env_update_keeps_unrelated_settings(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / ".env").write_text("CUSTOM_SETTING=keep\nCOBOL_RAG_LLM_MODEL=old\n")
            with patch.object(rag_machine, "ROOT", root):
                rag_machine.update_env({"COBOL_RAG_LLM_MODEL": "new"}, dry_run=False)
            contents = (root / ".env").read_text()
            self.assertIn("CUSTOM_SETTING=keep", contents)
            self.assertIn("COBOL_RAG_LLM_MODEL=new", contents)

    def test_optional_jcl_import_and_existing_manifest_preservation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            platform_root = root / "platform"
            source = root / "inputs"
            source.mkdir()
            files = [source / name for name in ("A.CBL", "A_result.txt", "A_controlflow.json")]
            for file in files:
                file.write_text("input")
            copybooks = root / "copybooks"
            copybooks.mkdir()
            (copybooks / "X.CPY").write_text("copybook")
            jobs = root / "jobs"
            (jobs / "nested").mkdir(parents=True)
            (jobs / "nested" / "JOB.JCL").write_text("//STEP EXEC PGM=A\n")
            program = rag_machine.ProgramInput("A", *files)
            with patch.object(rag_machine, "ROOT", platform_root):
                rag_machine.install_inputs([program], copybooks, replace=False, dry_run=False)
                manifest = platform_root / "programs" / "A" / "program.toml"
                self.assertNotIn("jcl =", manifest.read_text())
                original = manifest.read_text() + '# retain this comment\nrekt_bundle = "bundle"\n'
                manifest.write_text(original)
                rag_machine.install_inputs([program], copybooks, replace=False, dry_run=True, jcl_dir=jobs)
                self.assertEqual(manifest.read_text(), original)
                self.assertFalse((root / "control_flow/input/A/jcl").exists())
                rag_machine.install_inputs([program], copybooks, replace=False, dry_run=False, jcl_dir=jobs)
                updated = manifest.read_text()
                self.assertIn('jcl = "input/A/jcl"', updated)
                self.assertIn('# retain this comment\nrekt_bundle = "bundle"', updated)
                self.assertEqual((root / "control_flow/input/A/jcl/JOB.JCL").read_text(), "//STEP EXEC PGM=A\n")
                rag_machine.install_inputs([program], copybooks, replace=False, dry_run=False)
                self.assertEqual(manifest.read_text(), updated)

    def test_replace_jcl_updates_only_jcl_and_keeps_other_collision_guard(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            platform_root = root / "platform"
            inputs = root / "inputs"
            inputs.mkdir()
            files = [inputs / name for name in ("A.CBL", "A_result.txt", "A_controlflow.json")]
            for file in files:
                file.write_text("original")
            copybooks = root / "copybooks"
            copybooks.mkdir()
            (copybooks / "X.CPY").write_text("copy")
            jobs = root / "jobs"
            jobs.mkdir()
            (jobs / "JOB.JCL").write_text("old job")
            program = rag_machine.ProgramInput("A", *files)
            with patch.object(rag_machine, "ROOT", platform_root):
                rag_machine.install_inputs([program], copybooks, replace=False, dry_run=False, jcl_dir=jobs)
                imported = root / "control_flow" / "input" / "A"
                (jobs / "JOB.JCL").write_text("new job")
                with self.assertRaisesRegex(RuntimeError, "--replace-jcl"):
                    rag_machine.install_inputs([program], copybooks, replace=False, dry_run=False, jcl_dir=jobs)
                rag_machine.install_inputs([program], copybooks, replace=False, replace_jcl=True,
                                           dry_run=False, jcl_dir=jobs)
                self.assertEqual((imported / "jcl" / "JOB.JCL").read_text(), "new job")
                (files[0]).write_text("different COBOL")
                (jobs / "JOB.JCL").write_text("third job")
                with self.assertRaisesRegex(RuntimeError, "--replace-inputs"):
                    rag_machine.install_inputs([program], copybooks, replace=False, replace_jcl=True,
                                               dry_run=False, jcl_dir=jobs)
                self.assertEqual((imported / "jcl" / "JOB.JCL").read_text(), "new job")
                self.assertEqual((imported / "A.CBL").read_text(), "original")

    def test_jcl_validation_and_path_conflicts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaisesRegex(RuntimeError, "No JCL/procedure files"):
                rag_machine.jcl_files_in(root)
            (root / "JOB.JCL").write_text("job")
            (root / "nested").mkdir()
            (root / "nested/job.jcl").write_text("different job")
            with self.assertRaisesRegex(RuntimeError, "Duplicate JCL"):
                rag_machine.jcl_files_in(root)
        content = '[program]\nname = "A"\njcl = "custom/jobs"\n[other]\nvalue = 1\n'
        with self.assertRaisesRegex(RuntimeError, "different JCL"):
            rag_machine.add_jcl_setting(content, "input/A/jcl", replace=False)
        updated = rag_machine.add_jcl_setting(content, "input/A/jcl", replace=True)
        self.assertIn('jcl = "input/A/jcl"\n[other]\nvalue = 1', updated)

    def test_program_local_jcl_is_imported_only_for_its_program(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            platform_root = root / "platform"
            programs = []
            for name in ("A", "B"):
                source_dir = root / "inputs" / name
                source_dir.mkdir(parents=True)
                files = [source_dir / filename for filename in (
                    f"{name}.CBL", f"{name}_result.txt", f"{name}_controlflow.json"
                )]
                for file in files:
                    file.write_text("input")
                programs.append(rag_machine.ProgramInput(name, *files))
            jobs = root / "inputs" / "A" / "jcl"
            jobs.mkdir()
            (jobs / "JOB.JCL").write_text("//STEP EXEC PGM=A\n")
            copybooks = root / "copybooks"
            copybooks.mkdir()
            (copybooks / "X.CPY").write_text("copybook")
            with patch.object(rag_machine, "ROOT", platform_root):
                rag_machine.install_inputs(programs, copybooks, replace=False, dry_run=False)
            self.assertEqual((root / "control_flow/input/A/jcl/JOB.JCL").read_text(),
                             "//STEP EXEC PGM=A\n")
            self.assertFalse((root / "control_flow/input/B/jcl").exists())
            self.assertIn('jcl = "input/A/jcl"',
                          (platform_root / "programs/A/program.toml").read_text())
            self.assertNotIn('jcl =', (platform_root / "programs/B/program.toml").read_text())


if __name__ == "__main__":
    unittest.main()
