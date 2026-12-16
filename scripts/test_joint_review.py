import unittest
from joint_review import assess, issue_for

SHA = 'a' * 40


def vote(role, stance='support', sha=SHA, user='owner'):
    return dict(user=dict(login=user), body=f'{role} {stance} {sha}\nReason: crop stays clear\nTest: checked frame 60')


class JointReview(unittest.TestCase):
    def test_choose_thread(self):
        pr = dict(head=dict(ref='joint/248-motion'))
        self.assertEqual(issue_for(pr), '248')
        with self.assertRaises(ValueError):
            issue_for(dict(pr, body='Joint review: #250'))
        pr['head']['ref'] = 'routine'
        self.assertIsNone(issue_for(pr))
        self.assertEqual(issue_for(dict(pr, body='Intro\r\nJoint review: #248\r\n')), '248')

    def test_both_review_same_revision(self):
        comments = [vote('Codex'), vote('Codex'), vote('Claude', user='visitor'),
                    vote('Claude', sha='b' * 40)]
        self.assertEqual(assess(comments, SHA, 'owner')['Claude'], 'pending')
        comments.append(vote('Claude'))
        self.assertEqual(set(assess(comments, SHA, 'owner').values()), {'support'})
        comments.append(vote('Codex', 'object'))
        self.assertEqual(assess(comments, SHA, 'owner')['Codex'], 'object')
        self.assertEqual(set(assess(comments, 'c' * 40, 'owner').values()), {'pending'})

    def test_301_handoff_only(self):
        from joint_review import review_state
        pr = dict(head=dict(ref='joint/296-labels'), base=dict(ref='production/cloudflare'))
        own = dict(user=dict(login='owner'), body='Owner authorization #301 '+SHA+'\nScope: one PR\nRecorded by: Codex')
        votes = [vote('Codex'), own]
        self.assertEqual(set(review_state(301,pr,votes,SHA,'owner').values()),{'support'})
        self.assertIn('pending',review_state(302,pr,votes,SHA,'owner').values())
        self.assertIn('pending',review_state(301,pr,votes,'b'*40,'owner').values())
        votes.append(vote('Codex','object'))
        self.assertIn('object',review_state(301,pr,votes,SHA,'owner').values())

    def test_one_correction_only(self):
        from joint_review import review_state
        pr=dict(head=dict(ref='joint/296-labels'),base=dict(ref='production/cloudflare'),
                body='Follow-up to #301. Structured labels for #296.')
        auth=dict(user=dict(login='owner'),body='Owner authorization #303 '+SHA+'\nScope: correction\nRecorded by: Codex')
        votes=[vote('Codex'),auth]
        self.assertEqual(review_state(303,pr,votes,SHA,'owner')['Owner'],'support')
        self.assertIn('pending',review_state(304,pr,votes,SHA,'owner').values())
        self.assertIn('pending',review_state(303,dict(pr,body=''),votes,SHA,'owner').values())
        self.assertIn('pending',review_state(301,pr,votes,SHA,'owner').values())
        votes.append(dict(user=dict(login='owner'),body='Owner revoke #303 '+SHA))
        self.assertIn('object',review_state(303,pr,votes,SHA,'owner').values())

    def test_renderer_and_pinned_day_only(self):
        from joint_review import review_state
        def check(n, branch, sha, current, base='production/cloudflare'):
            pr=dict(head=dict(ref='joint/296-'+branch),base=dict(ref=base))
            auth=dict(user=dict(login='owner'),body=f'Owner authorization #{n} {sha}\nScope: handoff\nRecorded by: Codex')
            return review_state(n,pr,[auth,vote('Codex',sha=current)],current,'owner')
        day='04356ecd9b2b621f757abd7d785f5f8bec911e50'
        self.assertEqual(check(304,'studio-renderer',SHA,SHA)['Owner'],'support')
        self.assertEqual(check(304,'studio-renderer',SHA,day)['Owner'],'pending')
        self.assertIn('Claude',check(305,'studio-renderer',SHA,SHA))
        self.assertIn('Claude',check(304,'studio-renderer',SHA,SHA,'main'))
        self.assertEqual(check(305,'day-windows',day,day)['Owner'],'support')
        self.assertIn('Claude',check(305,'day-windows',SHA,SHA))

    def test_one_handoff_repair(self):
        from joint_review import review_state
        pr=dict(head=dict(ref='joint/296-handoffs'),base=dict(ref='production/cloudflare'),
                body='Existing handoffs only. No paid pass or publication.')
        user=dict(user=dict(login='owner'),body='Owner authorization #306 '+SHA+'\nScope: repair only\nRecorded by: Codex')
        votes=[vote('Codex'),user]
        self.assertEqual(review_state(306,pr,votes,SHA,'owner')['Owner'],'support')
        self.assertIn('Claude',review_state(307,pr,votes,SHA,'owner'))
        self.assertIn('Claude',review_state(306,dict(pr,body=''),votes,SHA,'owner'))
        self.assertEqual(review_state(306,pr,votes,'b'*40,'owner')['Owner'],'pending')
        self.assertEqual(review_state(306,pr,votes+[vote('Claude','object')],SHA,'owner')['Claude'],'object')

    def test_single_first_camera_pr(self):
        from joint_review import review_state
        pr=dict(head=dict(ref='joint/296-first-classification'),base=dict(ref='production/cloudflare'),
                body='One initial camera pass only. Maximum $0.24.')
        votes=[vote('Codex'),dict(user=dict(login='owner'),body='Owner authorization #307 '+SHA+'\nScope: one pass\nRecorded by: Codex')]
        self.assertEqual(review_state(307,pr,votes,SHA,'owner')['Owner'],'support')
        self.assertIn('Claude',review_state(308,pr,votes,SHA,'owner'))
        self.assertEqual(review_state(307,pr,votes,'c'*40,'owner')['Owner'],'pending')
        self.assertEqual(review_state(307,pr,votes+[vote('Claude','object')],SHA,'owner')['Claude'],'object')

    def test_owner_authorized_studio_317_only(self):
        from joint_review import review_state
        pr = dict(head=dict(ref='joint/315-studio-sight'),
                  base=dict(ref='production/cloudflare'), body='Joint review: #315')
        auth = dict(user=dict(login='owner'),
                    body='Owner authorization #317 '+SHA+'\nScope: Studio fixes only\nRecorded by: Codex')
        votes = [vote('Codex'), auth]
        self.assertEqual(review_state(317, pr, votes, SHA, 'owner'),
                         {'Codex':'support','Owner':'support'})
        self.assertIn('pending', review_state(318, pr, votes, SHA, 'owner').values())
        self.assertIn('pending', review_state(317, pr, votes, 'b'*40, 'owner').values())
        self.assertIn('pending', review_state(317, pr, [auth], SHA, 'owner').values())
        self.assertIn('pending', review_state(317, pr, [vote('Codex')], SHA, 'owner').values())
        self.assertIn('pending', review_state(317, pr, [vote('Codex'),
                      dict(auth, user=dict(login='visitor'))], SHA, 'owner').values())
        self.assertIn('pending', review_state(317, pr, [vote('Codex'),
                      dict(auth, body='Owner authorization #317 '+SHA)], SHA, 'owner').values())
        self.assertEqual(review_state(317,pr,votes+[vote('Claude','object')],SHA,'owner')['Claude'],'object')
        self.assertEqual(review_state(317,pr,votes+[vote('Codex','object')],SHA,'owner')['Codex'],'object')
        self.assertEqual(review_state(317,pr,votes+[dict(user=dict(login='owner'),
                         body='Owner revoke #317 '+SHA)],SHA,'owner')['Owner'],'object')
        self.assertIn('Claude',review_state(317,dict(pr,base=dict(ref='main')),votes,SHA,'owner'))
        sibling = dict(pr, head=dict(ref='joint/315-other'))
        self.assertIn('Claude',review_state(317,sibling,votes,SHA,'owner'))

    def test_missing_evidence(self):
        msg = vote('Claude')
        msg['body'] = msg['body'].split('\nTest')[0]
        self.assertEqual(assess([msg], SHA, 'owner')['Claude'], 'incomplete')


if __name__ == '__main__':
    unittest.main()

