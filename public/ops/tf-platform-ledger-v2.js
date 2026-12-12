// Shared queue calculation for Userscripts adapters and other clients of local-feed v2.
(() => {
  'use strict';

  const prefix = 'tf-ledger:v2:';
  const recordKey = (platform, sku) => `${prefix}listing:${platform}:${sku}`;
  const baselineKey = (platform) => `${prefix}baseline:${platform}`;

  function effectiveRecord(item, platform, stored) {
    const canonical = item.platforms[platform];
    const local = stored.get(recordKey(platform, item.sku));
    if (canonical?.status === 'posted' || platform === 'ebay') return canonical;
    if (local?.status === 'posted') return local;
    const baseline = stored.get(baselineKey(platform));
    if ((!canonical || canonical.status === 'unknown') && baseline) {
      return { status: 'not_posted', verifiedAt: baseline, evidence: ['Seller confirmed empty baseline'] };
    }
    return canonical || { status: 'unknown', evidence: [] };
  }

  function targetQueue(items, platform, stored, postedView = false) {
    return [...items].filter((item) => item.platforms.ebay?.status === 'posted'
      && (effectiveRecord(item, platform, stored).status === 'posted') === postedView);
  }

  globalThis.TFPlatformLedger = Object.freeze({ prefix, recordKey, baselineKey, effectiveRecord, targetQueue });
})();
