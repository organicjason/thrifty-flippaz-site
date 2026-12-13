/**
 * Thrifty Flippaz inbox sorter (Google Apps Script). Runs inside Jay's own Google account, every 10 minutes.
 * Jay drops everything into ONE folder: "01 Inbox". This files each new upload into a subfolder by type:
 *   Videos, Photos, Screenshots, Audio, Documents, Other
 * An exact copy (same name and same size as a file already sorted) goes to Trash instead (recoverable 30 days).
 * Files under 2 minutes old are left until next run, so half-finished uploads aren't touched.
 * The video pipeline reads 01 Inbox including its subfolders, so sorted videos still get picked up.
 * Setup: docs/DRIVE.md "Inbox sorter". Run setup() once; it creates the 10-minute trigger.
 */
const ENTRY_ID = '1VveMrebOyeqIb-imdOAdUBIBwqzXDEAa'; // Thrifty Flippaz/01 Inbox (drop new item photos here)
const SUBFOLDERS = ['Videos', 'Photos', 'Screenshots', 'Audio', 'Documents', 'Other'];
const RULES = [
  ['Videos', /\.(mov|mp4|m4v|avi|3gp)$/i, /^video\//],
  ['Photos', /\.(heic|heif|jpe?g|webp|dng|tiff?)$/i, null],
  ['Screenshots', /\.png$/i, null], // iPhone screenshots save as PNG; camera photos as HEIC/JPG
  ['Audio', /\.(m4a|mp3|wav|aac|caf)$/i, /^audio\//],
  ['Documents', /\.(pdf|docx?|txt|csv|xlsx?|rtf|pages|numbers)$/i, /(pdf|document|spreadsheet|presentation|text\/)/],
];

function sortInbox() {
  const entry = DriveApp.getFolderById(ENTRY_ID);
  const folders = {};
  SUBFOLDERS.forEach(n => {
    const it = entry.getFoldersByName(n);
    folders[n] = it.hasNext() ? it.next() : entry.createFolder(n);
  });
  const seen = {};
  SUBFOLDERS.forEach(n => {
    const it = folders[n].getFiles();
    while (it.hasNext()) { const f = it.next(); seen[f.getName() + '|' + f.getSize()] = true; }
  });
  let moved = 0, trashed = 0, skipped = 0;
  const files = entry.getFiles();
  while (files.hasNext()) {
    const f = files.next();
    if (Date.now() - f.getDateCreated().getTime() < 2 * 60 * 1000) { skipped++; continue; }
    const name = f.getName(), key = name + '|' + f.getSize();
    try {
      if (seen[key]) { f.setTrashed(true); trashed++; continue; }
      let type = 'Other';
      for (const [n, ext, mime] of RULES) {
        if (ext.test(name) || (mime && mime.test(f.getMimeType()))) { type = n; break; }
      }
      f.moveTo(folders[type]);
      seen[key] = true;
      moved++;
    } catch (e) {
      skipped++;
      console.warn('Left in place: ' + name + ' (' + e.message + ')');
    }
  }
  console.log('Sorted ' + moved + ', trashed ' + trashed + ' exact copies, left ' + skipped + ' for later');
}

function setup() {
  ScriptApp.getProjectTriggers()
    .filter(t => t.getHandlerFunction() === 'sortInbox')
    .forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('sortInbox').timeBased().everyMinutes(10).create();
  sortInbox();
}
