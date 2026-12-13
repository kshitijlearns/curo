/**
 * CURO's colours (v4, "soft editorial", D248). Every colour in the web app comes from this list:
 * the CSS tokens in globals.css, the persona orbs, the recap and the charts. palette.test.ts
 * fails on any hex code outside it, so a stray colour can't creep in.
 *
 * The design system: off-white paper, midnight-navy text, soft lavender and peach surfaces, and
 * one accent, coral, used only for what you can act on, what's active and progress. The last
 * four entries are quiet tints of those colours for chips, tracks and placeholders.
 */
export const PALETTE = {
  coral: '#FF7954', // primary CTAs, active states, progress
  lavender: '#E5E5F9', // primary cards and containers
  peach: '#FBE4DC', // secondary cards and supporting surfaces
  offWhite: '#F8F8FC', // the app background
  white: '#FFFFFF', // navigation and inputs
  navy: '#151C30', // headings and primary text
  muted: '#666977', // descriptions and secondary text
  lightGrey: '#EDEDF2', // inactive states and dividers
  // tints
  coralDeep: '#F0623C', // pressed coral
  lavenderDeep: '#D8D7F6', // chips on lavender, step outlines
  lavenderInk: '#B9B6EC', // placeholder lines, quiet strokes
  peachDeep: '#F7CFC2', // pills on peach
} as const;

/** The surfaces a card can sit on. */
export type Tone = 'lavender' | 'peach' | 'white' | 'navy' | 'coral';

/** Cards in a list alternate between the two pastel surfaces. */
export const TONES: Tone[] = ['lavender', 'peach'];
export const toneAt = (i: number): Tone => TONES[((i % TONES.length) + TONES.length) % TONES.length];

/** A persona's stored colour name → its tone (the stored names are kept so identities stay). */
export const PERSONA_TONE: Record<string, Tone> = {
  blue: 'lavender',
  lavender: 'navy',
  pink: 'peach',
  ink: 'coral',
  gray: 'white',
};
