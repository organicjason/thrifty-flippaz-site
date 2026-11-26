// Render the private issue dashboard without committing to the website branch.
module.exports = async function sync({github, context, plan}) {
  const repo = context.repo;
  const api = github.rest.issues;
  const all = await github.paginate(api.listForRepo, {...repo, state: 'all', per_page: 100});
  const issues = all.filter(i => !i.pull_request);
  const owned = marker => issues.find(i => i.user?.login === 'github-actions[bot]' && i.body?.startsWith(marker));
  const write = async (existing, title, body) => {
    if (!existing) return (await api.create({...repo, title, body})).data;
    if (existing.body !== body || existing.title !== title || existing.state !== 'open')
      await api.update({...repo, issue_number: existing.number, title, body, state: 'open'});
    return existing;
  };
  const jobs = [];
  for (const j of plan.jobs) {
    const marker = '<!-- tf-job:' + j.id + ' -->';
    const body = marker + '\nSector: ' + j.sector + '\n\nAcceptance check: ' + j.accept;
    const item = owned(marker) || await write(null, j.id + ' · ' + j.title, body);
    jobs.push({item, sector: j.sector, initial: j.initial});
  }
  // Additional workers can open sector-tagged issues without changing the seed plan.
  for (const item of issues) {
    const sector = plan.sectors.find(s => item.body?.split('\n').includes('Sector: ' + s));
    if (sector && !jobs.some(j => j.item.number === item.number))
      jobs.push({item, sector, initial: 'Ready'});
  }
  const lines = ['<!-- tf-progress-v1 -->', '# Workbench progress', '',
    'Generated from GitHub work orders. Closure alone does not verify a live result.', ''];
  for (const sector of plan.sectors) {
    lines.push('### ' + sector, '');
    const group = jobs.filter(j => j.sector === sector);
    if (!group.length) lines.push('No tracked work order.');
    for (const {item, initial} of group) {
      const states = item.labels.map(l => typeof l === 'string' ? l : l.name);
      const state = item.state === 'closed' ? 'Closed' : states.includes('needs-jason') ? 'Needs Jason' :
        states.includes('blocked') ? 'Waiting' : item.assignees.length ? 'Claimed' : initial;
      lines.push('- #' + item.number + ' — ' + state);
    }
    lines.push('');
  }
  const marker = lines[0];
  await write(owned(marker), 'Workbench · Progress', lines.join('\n'));
};
