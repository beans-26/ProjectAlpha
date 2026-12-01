---
name: Hotdog ni Besh
description: Phone-first POS and order queue for a working food stall.
colors:
  bun-cream: "#f7f0e4"
  wrapper-white: "#ffffff"
  napkin-line: "#e8dcc6"
  grill-mark-brown: "#8a7560"
  burnt-ink: "#2a1d12"
  toasted-brown: "#5c4632"
  ketchup-red: "#c0261a"
  ketchup-pressed: "#8f1b12"
  ketchup-wash: "#fbe3df"
  pickle-green: "#1f6b3a"
  pickle-wash: "#e3f1e6"
  mustard-yellow: "#e8b10f"
  charcoal-grill: "#3d2817"
typography:
  display:
    fontFamily: "Fredoka, Nunito, system-ui, sans-serif"
    fontSize: "clamp(1.9rem, 4.5vw, 2.45rem)"
    fontWeight: 700
    lineHeight: 1.1
  headline:
    fontFamily: "Fredoka, Nunito, system-ui, sans-serif"
    fontSize: "1.7rem"
    fontWeight: 700
    letterSpacing: "-0.02em"
  title:
    fontFamily: "Fredoka, Nunito, system-ui, sans-serif"
    fontSize: "1.2rem"
    fontWeight: 700
  title-sm:
    fontFamily: "Fredoka, Nunito, system-ui, sans-serif"
    fontSize: "1.08rem"
    fontWeight: 700
  body:
    fontFamily: "Nunito, system-ui, sans-serif"
    fontSize: "0.95rem"
    fontWeight: 400
    lineHeight: 1.4
  body-sm:
    fontFamily: "Nunito, system-ui, sans-serif"
    fontSize: "0.88rem"
    fontWeight: 400
  label:
    fontFamily: "Nunito, system-ui, sans-serif"
    fontSize: "0.8rem"
    fontWeight: 600
  label-caps:
    fontFamily: "Nunito, system-ui, sans-serif"
    fontSize: "0.72rem"
    fontWeight: 700
    letterSpacing: "0.04em"
rounded:
  sm: "12px"
  md: "14px"
  lg: "18px"
  pill: "999px"
spacing:
  xs: "6px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "20px"
  2xl: "24px"
components:
  button-primary:
    backgroundColor: "{colors.burnt-ink}"
    textColor: "{colors.wrapper-white}"
    rounded: "{rounded.sm}"
    padding: "10px 15px"
    height: "44px"
  button-primary-hover:
    backgroundColor: "{colors.toasted-brown}"
  button-pay:
    backgroundColor: "{colors.ketchup-red}"
    textColor: "{colors.wrapper-white}"
    rounded: "{rounded.sm}"
    height: "56px"
  button-pay-pressed:
    backgroundColor: "{colors.ketchup-pressed}"
  button-secondary:
    backgroundColor: "{colors.wrapper-white}"
    textColor: "{colors.burnt-ink}"
    rounded: "{rounded.sm}"
    height: "44px"
  button-secondary-hover:
    backgroundColor: "{colors.bun-cream}"
  button-danger:
    backgroundColor: "{colors.ketchup-wash}"
    textColor: "{colors.ketchup-red}"
    rounded: "{rounded.sm}"
    height: "44px"
  button-success:
    backgroundColor: "{colors.pickle-wash}"
    textColor: "{colors.pickle-green}"
    rounded: "{rounded.sm}"
    height: "44px"
  input:
    backgroundColor: "{colors.wrapper-white}"
    textColor: "{colors.burnt-ink}"
    rounded: "{rounded.sm}"
    padding: "11px 13px"
    height: "44px"
  card:
    backgroundColor: "{colors.wrapper-white}"
    rounded: "{rounded.lg}"
    padding: "20px"
  chip-category:
    backgroundColor: "{colors.wrapper-white}"
    textColor: "{colors.burnt-ink}"
    rounded: "{rounded.pill}"
    height: "44px"
  chip-category-active:
    backgroundColor: "{colors.burnt-ink}"
    textColor: "{colors.wrapper-white}"
  tag-success:
    backgroundColor: "{colors.pickle-wash}"
    textColor: "{colors.pickle-green}"
    rounded: "{rounded.pill}"
    padding: "3px 10px"
  tag-warning:
    backgroundColor: "{colors.mustard-yellow}"
    textColor: "{colors.burnt-ink}"
    rounded: "{rounded.pill}"
    padding: "3px 10px"
  tag-danger:
    backgroundColor: "{colors.ketchup-wash}"
    textColor: "{colors.ketchup-red}"
    rounded: "{rounded.pill}"
    padding: "3px 10px"
  nav-link:
    textColor: "{colors.toasted-brown}"
    rounded: "{rounded.sm}"
    padding: "10px 12px"
    height: "44px"
  nav-link-active:
    backgroundColor: "{colors.ketchup-wash}"
    textColor: "{colors.ketchup-red}"
---

# Design System: Hotdog ni Besh

## Overview

**Creative North Star: "The Condiment Counter"**

The interface is a clean stall counter: warm cream paper, white wrappers laid on it, brown ink for everything you read. Color is applied like condiments. Each one has a single job and is used sparingly. Ketchup red means *pay* or *you are here*. Mustard yellow means *attention*: the focus ring and warning tags. Pickle green means *done* or *good*. When a screen gets busy, the condiments are what the eye finds first, so they must never be spent on decoration.

Density is set by the rush-hour counter, not by a desktop dashboard. Every tappable thing is at least 44px tall, the Pay button is 56px, and surfaces are flat white cards with a 1px napkin-colored border, never shadows. Personality comes from two places only: the rounded, friendly Fredoka on headings and prices, and the generous corner radii. Everything else stays plain so a hurried cashier can work one-handed on a phone.

The system is light-only (`data-theme="light"` on `<html>`). There is no dark theme.

**Key Characteristics:**
- Warm cream ground (Bun Cream) with white cards and brown text; no pure black, no cool greys.
- Three condiment signals with fixed meanings: red = pay/active/danger, yellow = focus/warning, green = success/available.
- Flat by default: 1px borders separate surfaces; one shadow exists in the whole system.
- Chunky and friendly controls: 44px minimum, 12–18px corners, bold labels.
- Fredoka for headings and every money figure; Nunito for everything else.

## Colors

A warm, food-stall palette: cream and brown neutrals carry the screen, and three condiment colors carry meaning.

### Primary
- **Ketchup Red**: the action and identity color. The Pay / Received buttons, the active nav item, progress and bar-chart fills, the loading spinner, and destructive actions. **Ketchup Pressed** is its hover/pressed state and the text color in error alerts. **Ketchup Wash** is its soft fill for active nav, danger buttons, disabled tags and error alerts.

### Secondary
- **Pickle Green**: success and availability. "Available" and in-cart badges, success buttons, info alerts, the cashier role badge. Always paired with **Pickle Wash** as its fill.

### Tertiary
- **Mustard Yellow**: attention. The 3px focus ring on inputs and warning tags (with Burnt Ink text on top, never white).

### Neutral
- **Bun Cream**: the page background, hover fills, media wells behind product photos, and empty-state boxes.
- **Wrapper White**: every card, panel, modal, sidebar, topbar and input surface.
- **Napkin Line**: the 1px border on every surface, dividers, and empty bar tracks.
- **Grill-Mark Brown**: control borders (inputs, secondary buttons, quantity steppers, category chips), the hover border on cards, and dashed empty-state borders.
- **Burnt Ink**: all primary text, the primary (non-pay) button, the active category chip, and avatars.
- **Toasted Brown**: secondary text, labels, inactive nav links, and the primary button's hover.
- **Charcoal Grill**: used only as the far end of the gradient on the featured "Today's Sales" card.

### Named Rules
**The One Job Per Condiment Rule.** Red, yellow and green each mean exactly one thing (pay/active/danger, attention, success). Never use a condiment color to decorate, and never swap meanings, such as green for a primary action.

**The Red Means Pay Rule.** On the Orders screen, the only filled red controls are Pay and the payment window's "Yes, Payment Received" button. Menu prices are Burnt Ink, and other primary actions use Burnt Ink.

## Typography

**Display Font:** Fredoka (with Nunito, system-ui)
**Body Font:** Nunito (with system-ui)

**Character:** Fredoka's soft, rounded letterforms give the stall its friendly voice on headings and prices; Nunito is a calm, rounded sans that stays readable at small sizes on phones.

### Hierarchy
- **Display** (Fredoka 700, clamp(1.9rem, 4.5vw, 2.45rem), 1.1): the featured Today's Sales figure on the dashboard only.
- **Headline** (Fredoka 700, 1.7rem, −0.02em): KPI and stat values.
- **Title** (Fredoka 700, 1.2rem): the topbar page title, and also modal and auth headings.
- **Title Small** (Fredoka 700, 1.08rem): panel headings, plus cart totals, line totals and the payment total, all of which use Fredoka.
- **Body** (Nunito 400, 0.95rem, 1.4): inputs, list content, and quantities.
- **Body Small** (Nunito 400, 0.88rem): alerts, secondary copy, and "muted" helper text (0.9rem).
- **Label** (Nunito 600, 0.8rem): field labels, KPI labels, and metadata.
- **Label Caps** (Nunito 700, 0.72rem, 0.04em, uppercase): role labels and the featured-card badge.

### Named Rules
**The Money Is Fredoka Rule.** Every peso amount the cashier or manager reads (prices, line totals, cart total, payment total, KPI values) is set in Fredoka 700. Body text never is.

## Layout

On wider screens: a 250px sticky sidebar plus a content column (max 1320px, 24px padding) under a sticky white topbar. Spacing steps are 6, 8, 12, 16, 20 and 24px. Cards use 16–20px internal padding, and grids use 12–18px gaps.

Responsive steps:
- **≤1024px:** the POS splits into a single column; the menu grid drops from 3 to 2 columns; KPI grids drop to 2; a fixed **mobile cart bar** pins to the bottom (12px from the edges, above the safe area) carrying the total and the Pay button.
- **≤820px:** the sidebar becomes an off-canvas drawer (slides in over 0.2s with a backdrop), opened from a 44px menu button in the topbar.
- **≤600px:** content and panel padding tighten to 16px; the topbar to 10px × 16px.

### Named Rules
**The Thumb Reach Rule.** On phones, the money action lives at the bottom of the screen (the mobile cart bar), never only at the top.

## Elevation & Depth

Flat. Surfaces are separated by tone (white on cream) and 1px Napkin Line borders, not shadows; the restyle explicitly sets `box-shadow: none` on cards, modals, the sidebar and the mobile cart bar. Hover on cards is a border darkening to Grill-Mark Brown, not a lift.

### Shadow Vocabulary
- **Featured lift** (`box-shadow: 0 10px 24px rgba(44, 29, 17, 0.16)`): only on the dark featured Today's Sales card on the dashboard.
- **Mustard focus ring** (`box-shadow: 0 0 0 3px` Mustard Yellow): focus state for inputs. It marks state rather than adding depth.

### Named Rules
**The Flat Counter Rule.** No new shadows. If something needs to stand out, give it a border, a tone change or a condiment, not elevation.

## Shapes

Soft, generous rounding throughout, sized by role: 12px for controls (buttons, inputs, nav links, quantity steppers, alerts), 14px for nested items (cart lines, payment summary, empty states, the mobile cart bar), 18px for top-level cards, panels and modals, and fully round pills for category chips and status tags. Borders are always 1px solid, except dashed Grill-Mark Brown on empty states. Product photos sit in a Bun Cream well cropped to 4:3.

## Components

### Buttons
Chunky and friendly: 44px minimum height, 12px corners, Nunito 700 labels, a 1px press-down on tap (0.08s).
- **Primary:** Burnt Ink fill, white label; hover/pressed → Toasted Brown.
- **Pay / Checkout:** Ketchup Red fill, white label, **56px** tall, 1rem label, never wraps; pressed → Ketchup Pressed. One per screen.
- **Secondary / Mini:** white fill, Burnt Ink label, 1px Grill-Mark Brown border; hover → Bun Cream.
- **Danger:** Ketchup Wash fill, Ketchup Red label and 1px border. **Success:** the Pickle equivalent.
- **Disabled:** 55% opacity, not-allowed cursor.

### Chips & Tags
- **Category chips:** 44px pills, white with a Grill-Mark Brown border; active = Burnt Ink fill, white text.
- **Status tags:** small pills (3px × 10px, 700 weight): Pickle (active/available), Mustard with ink text (warning), Ketchup Wash (disabled/admin), Bun Cream with Toasted Brown text (neutral/cashier).

### Cards / Containers
- **Corner Style:** 18px.
- **Background:** Wrapper White on Bun Cream.
- **Shadow Strategy:** none (see Elevation).
- **Border:** 1px Napkin Line; Grill-Mark Brown on hover for tappable cards.
- **Internal Padding:** 20px (16px on phones).

### Inputs / Fields
- **Style:** white, 1px Grill-Mark Brown border, 12px corners, 44px tall, 11px × 13px padding. Placeholder in Toasted Brown at 70% opacity.
- **Focus:** border turns Burnt Ink and a 3px Mustard ring appears.
- **Error:** Ketchup Red border, with a 0.82rem Ketchup Red message below.
- **Labels:** 0.85rem in Toasted Brown, 6px above the field.

### Navigation
- **Sidebar:** white, 1px right border; links 44px tall, Toasted Brown 600; hover = Bun Cream fill + ink text; active = Ketchup Wash fill + Ketchup Red 700. Count badges are solid Ketchup Red pills.
- **Topbar:** sticky white bar with a 1px bottom border, the page title in Fredoka, and the profile chip with an ink avatar (44px, 12px corners) on the right.
- **Mobile:** the drawer described under Layout.

### Quantity Stepper (signature)
A white, bordered 12px capsule holding two 44 × 44px −/+ buttons around the count (min 36px wide, 0.95rem). Next to it sits a 44px square remove button in Ketchup Wash with a red border. Built for fast thumb tapping at the counter.

### Mobile Cart Bar (signature)
The bottom-pinned white bar on the Orders screen at ≤1024px: item count and Fredoka total on the left, "View order" and the Ketchup Red Pay button on the right. "View order" opens the order as a bottom sheet (18px top corners, Burnt Ink backdrop at 45%) instead of scrolling past the menu.

### Payment Window (signature)
Two steps, both intentional. Step 1: Total, customer name, cash received (Fredoka), quick-cash buttons in Fredoka (selected = Burnt Ink fill), and a large readout. The readout reads "Change" in Pickle Green on Pickle Wash when the cash covers the total, and "Still needed" in Burnt Ink when it doesn't. It is never red before the cashier commits. The step ends with a Burnt Ink "Confirm Payment" button. Step 2 asks "Did you receive ₱X in cash?", repeats the change, and commits with the 56px Ketchup Red "Yes, Payment Received" button.

### Undo Bar
A Burnt Ink bar with white text and a Mustard "Undo" button, pinned near the bottom (above the cart bar on phones) for 6 seconds after Clear or removing a line.

### Featured Sales Card (signature)
The one dark, lifted element in the system: a Burnt Ink → Charcoal Grill diagonal gradient with white text, a translucent white caps badge, and the Display-size Today's Sales figure. It spans the full KPI row on the dashboard.

## Do's and Don'ts

### Do:
- **Do** keep every tappable control at least 44px (`--touch`) and the money action at 56px (`--pay`).
- **Do** reference the tokens (`--ketchup`, `--ink`, `--line`, `--r-sm`…) in new CSS; never hard-code their hex values.
- **Do** set prices and totals in Fredoka 700 with `white-space: nowrap`.
- **Do** separate surfaces with a 1px Napkin Line border on Wrapper White over Bun Cream.
- **Do** show keyboard focus with the Mustard ring: inputs get an ink border plus a 3px Mustard ring; buttons and links get a 2px Burnt Ink ring inside a 3px Mustard ring (set globally in `frontend/src/orders.css`).
- **Do** put text on Mustard Yellow in Burnt Ink.

### Don't:
- **Don't** add shadows, glassmorphism or `backdrop-filter`; the restyle deliberately removed them.
- **Don't** use Ketchup Red for anything decorative, or put a second filled red button next to Pay.
- **Don't** introduce colors outside the palette. The amber customer-name tag in Transactions (`#fef3c7` / `#92400e`) is an off-token one-off to fold into Mustard or Bun Cream, not a pattern to copy.
- **Don't** use Nunito weight 500. Only 400, 600, 700 and 800 are loaded, so use 600.
- **Don't** add a dark theme by inverting colors. The system is light-only by design today.
