import { defineCollection, z } from 'astro:content';
import { glob } from 'astro/loaders';
import { guideJson } from './lib/guideTemplate';

const guideCategory = z.enum([
  'Selling',
  'Identification',
  'Situation',
  'Product Story',
  'Quick Check',
  'BOLO',
]);

const guides = defineCollection({
  loader: glob({ pattern: '**/*.md', base: './src/content/guides' }),
  schema: z.object({
    title: z.string(),
    slug: z.string(),
    category: guideCategory,
    snippet: z.string(),
    order: z.number(),
    image: z.string().optional(),
    jumpPills: z.boolean().optional(),
    // Search-result title and description, when the page title isn't the best words for search.
    seoTitle: z.string().optional(),
    seoDescription: z.string().optional(),
    // Words matched against available shop item titles; matches show as "From the shop".
    shop: z.array(z.string()).optional(),
  }),
});

const productFields = {
  title: z.string(),
  slug: z.string(),
  price: z.number(),
  status: z.enum(['available', 'hold', 'sold']),
  category: z.enum(['clothes', 'coins', 'stickers', 'antiques']),
  maker: z.string(),
  era: z.string(),
  keyMarks: z.string(),
  condition: z.string(),
  soldCompRange: z.string().default(""),
  included: z.string(),
  listingUrl: z.string().optional(),
  ebayUrl: z.string().optional(),
  marketplaceUrl: z.string().optional(),
  // Record only after the seller checks Marketplace and confirms this item has no listing.
  marketplaceNotPostedOn: z.string().date().optional(),
  shipping: z.number().optional(),
  stockNote: z.string().optional(),
  bestOffer: z.boolean().optional(),
  image: z.string().optional(),
  guideSlug: z.string().optional(),
  // Optional first line for Instagram/Facebook captions, in Jay's voice (src/lib/social.ts).
  hook: z.string().optional(),
  /** Real sold comparables: same or near-identical items that actually sold. */
  comps: z
    .array(
      z.object({
        title: z.string(),
        price: z.number(),
        shipping: z.number().optional(), // shipping the buyer paid, as shown on the sale
        date: z.string(), // YYYY-MM-DD the comp sold
        source: z.string(), // eBay, Poshmark, auction house, ...
        url: z.string().optional(),
        image: z.string().optional(), // thumbnail of the comp itself
        note: z.string().optional(), // how it differs from ours
      }),
    )
    .optional(),
  /** Live asking prices elsewhere (not sales), with the day we checked. */
  asking: z
    .array(z.object({ title: z.string(), price: z.number(), source: z.string(), url: z.string(), seen: z.string() }))
    .optional(),
  /** Plain reason our price sits where it does against the comps. */
  priceWhy: z.string().optional(),
  /** What it's worth by shape: [{ when: 'Clean, no flaws', range: '$80–$90' }] */
  valueGuide: z.array(z.object({ when: z.string(), range: z.string() })).optional(),
};

const products = defineCollection({
  loader: glob({ pattern: '**/*.md', base: './src/content/products' }),
  schema: z.object(productFields),
});

// The Vault: past finds, seeded from the Vice Vintage ATX highlights pull.
// Distinct schema from products: brand/era/category/soldRange + story links.
// Photos are BLOCKED until a logged-in browser session saves the frames,
// so entries carry photoStatus and may have no image yet.
const vault = defineCollection({
  loader: glob({ pattern: '**/*.md', base: './src/content/vault' }),
  schema: z.object({
    title: z.string(),
    slug: z.string(),
    brand: z.string(),
    era: z.string(),
    price: z.number(),
    dateListed: z.string(),
    category: z.string(),
    soldRange: z.string(),
    storyUrlMain: z.string().optional(),
    storyUrlDetail: z.string().optional(),
    photoStatus: z.string(),
    image: z.string().optional(),
    guideSlug: z.string().optional(),
  }),
});

const pages = defineCollection({
  loader: glob({ pattern: '**/*.md', base: './src/content/pages' }),
  schema: z
    .object({
      title: z.string(),
      slug: z.string(),
      headline: z.string().optional(),
      subhead: z.string().optional(),
      proofFeedback: z.string().optional(),
      proofSold: z.string().optional(),
      proofSince: z.string().optional(),
      storeUrl: z.string().optional(),
      payoutCollection: z.number().optional(),
      payoutFees: z.number().optional(),
      payoutCommission: z.number().optional(),
      payoutOwner: z.number().optional(),
    })
    .passthrough(),
});

// Guides written as data (src/content/guide-data/<slug>.json), rendered by src/lib/guideTemplate.ts.
const guideData = defineCollection({
  loader: glob({ pattern: '*.json', base: './src/content/guide-data' }),
  schema: guideJson,
});

export const collections = { guides, guideData, products, pages, vault };
