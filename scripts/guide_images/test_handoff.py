import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
import apply
import find
import reuse
from auto_pick import select_round


class Scores:
    def score(self, description, images):
        return [0.71]*len(images)


class Handoff(unittest.TestCase):
    def test_applied_legacy_round_does_not_hold_new_brief(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/"r1"
            folder.mkdir()
            (folder/"candidates.json").write_text("{}")
            (folder/"picks.json").write_text("{}")
            self.assertTrue(find.pending_review(tmp))
            (folder/"applied.json").write_text('{"figures":1}')
            self.assertFalse(find.pending_review(tmp))
            second=Path(tmp)/"r2"
            second.mkdir()
            (second/"candidates.json").write_text("{}")
            self.assertTrue(find.pending_review(tmp))

    def test_anchor_repair_avoids_guessing(self):
        points=[dict(point="Blue Bell",query="denim",anchor="Blue Bell"),
                dict(point="tag",query="tag",anchor="tag")]
        valid=find.complete_targets(points,"## First\nBlue Bell tag\n## Second\nInside tag")
        self.assertEqual(len(valid),1)
        self.assertEqual(valid[0]["section"],"First")
        self.assertEqual(valid[0]["description"],"Blue Bell")
        self.assertNotIn("section",points[1])

    def test_reuse_score_and_apply_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            archive=root/"archive"
            data=root/"writer"
            target=root/"src/content/guide-data/jeans.json"
            target.parent.mkdir(parents=True)
            target.write_text(json.dumps(dict(checks=[dict(title="Patch",figures=[dict(src="unpaired")])])))
            plan=root/"data/guide-quality/jeans.json"
            plan.parent.mkdir(parents=True)
            points=[]
            for i,tag in enumerate(("Older","Later")):
                c=dict(title="jeans",license="CC BY",page=f"https://commons.wikimedia.org/{i}",
                       image=f"https://upload.wikimedia.org/{i}.jpg",creator="Photographer")
                points.append(dict(section="Patch",point="Patch "+tag,anchor="Patch",tag=tag,query="jeans",description="patch",
                                   candidates=[c,dict(c,license="CC BY-NC"),dict(c,image="file:///tmp/a")]))
            plan.write_text(json.dumps(dict(sectionRequirements=[dict(title="Patch",requiredPhotos=2,comparisonRequired=True)])))
            folder=archive/"jeans/r1"
            folder.mkdir(parents=True)
            (folder/"candidates.json").write_text(json.dumps(dict(slug="jeans",points=points)))
            targets=[{k:v for k,v in p.items() if k!="candidates"} for p in points]
            self.assertEqual(reuse.seed(archive,data,"jeans",targets),2)
            out=data/"jeans/r0"
            photo=Image.new("RGB",(60,80),"blue")
            with patch("auto_pick.fetch_image",return_value=photo):
                self.assertEqual(select_round(str(out),Scores(),.24,.02)["selected"],2)
            with patch.object(apply,"ROOT",str(root)),patch.object(apply,"fetch_image",return_value=photo):
                self.assertEqual(apply.assemble_comparisons([str(out)],"jeans"),2)
                self.assertEqual(apply.assemble_comparisons([str(out)],"jeans"),0)
            figs=json.loads(target.read_text())["checks"][0]["figures"]
            self.assertEqual([f["tag"] for f in figs],["Older","Later"])
            self.assertNotEqual(figs[0]["src"],figs[1]["src"])
