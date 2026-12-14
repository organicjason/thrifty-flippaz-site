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

    def test_missing_evidence(self):
        msg = vote('Claude')
        msg['body'] = msg['body'].split('\nTest')[0]
        self.assertEqual(assess([msg], SHA, 'owner')['Claude'], 'incomplete')


if __name__ == '__main__':
    unittest.main()
