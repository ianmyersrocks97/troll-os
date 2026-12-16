import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import g1_job as job


def response(**fields):
    return dict(model="local-second", _served_by="openai/a2-nanbeige",
                choices=[dict(message=dict(content="4"))],
                usage=dict(prompt_tokens=36, completion_tokens=2)) | fields


class Job(unittest.TestCase):
    def test_alias_needs_backend(self):
        for changes in [dict(_served_by=None), dict(_served_by="wrong"),
                        dict(model="hive-default"), dict(model="unknown")]:
            with self.assertRaises(ValueError):
                job.validate(response(**changes), "local-second")

    def test_measured_generation(self):
        job.validate(response(_served_by=None), "local-second", measured=2)
        for count in (True, 0, -1, 17):
            with self.assertRaises(ValueError):
                job.validate(response(_served_by=None), "local-second", measured=count)
        with self.assertRaises(ValueError):
            job.validate(response(_served_by="wrong"), "local-second", measured=2)

    def test_backend_identity(self):
        for model in job.BACKENDS:
            job.validate(response(model=model, _served_by=None), "hive-default")

    def test_response_limits(self):
        for fields in [dict(choices=[]), dict(choices=[dict(message=dict(content="5"))]),
                       *[dict(usage=dict(prompt_tokens=p, completion_tokens=c))
                         for p,c in [(37,1), (36,0), (36,True), (36,17)]]]:
            with self.assertRaises(ValueError):
                job.validate(response(**fields), "local-second")

    def test_process_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            record = job.validate(response(), "local-second")
            job.save(folder, record)
            with self.assertRaises(FileExistsError):
                job.save(folder, record)
            self.assertEqual(len(list(folder.iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
