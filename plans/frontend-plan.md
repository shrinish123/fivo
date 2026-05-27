# Fivo (EchoVault) - Frontend Implementation Plan

## 1. Product Overview

Fivo is a **voice-first financial management app** with both mobile and desktop/web interfaces. Users interact via voice commands and AI chat to track spending, view analytics, and get personalized financial insights.

### Core Screens (from designs)

| # | Screen | Mobile | Web |
|---|--------|--------|-----|
| 1 | **Dashboard/Home** | Bottom nav, net worth hero, income/expense bento cards, recent activity list, sparkline chart | Side nav (264px), voice input hero bar, two-column grid (financial snapshot + AI insights), recent activity table |
| 2 | **Transactions/History** | Search bar, horizontal filter chips, date-grouped transaction list | Side nav, top search bar, filter chips + advanced filters button, transaction rows with payment method tags, export/AI insight bento |
| 3 | **AI Chat/Assistant** | Chat bubbles (user right, AI left), inline bar charts, AI insight cards, text input + mic button | Side nav, full chat canvas, horizontal bar chart visualizations, "Sonic Strategy" cards, pinned input bar with attachment + mic |
| 4 | **Analytics** | Donut chart with legend, AI glassmorphism insight card, top category list with progress bars | Side nav, 3-column summary cards, area/bar spending trend chart, donut chart, top spending categories, budget vs actual comparison, AI insights engine section |
| 5 | **Voice Recording** | Bottom sheet overlay (dark scrim), waveform visualization, real-time transcription text, pulsing mic button | Full-screen modal overlay, larger waveform, transcription text, orbital voice button with glow rings |

---

## 2. Design System Inventory

### Color Tokens (Material Design 3 - Dark Theme)

```
Primary:              #6BD8CB
Primary Container:    #29A195
On Primary:           #003732
Background/Surface:   #131318
Surface Container:    #1F1F24
Surface Container Low: #1B1B20
Surface Container High: #2A292F
Surface Container Highest: #35343A
Surface Container Lowest: #0E0E13
On Surface:           #E4E1E9
On Surface Variant:   #BCC9C6
Outline:              #879391
Outline Variant:      #3D4947
Error:                #FFB4AB
Tertiary:             #FFB59A
Secondary:            #A6CFC8
```

### Typography

- **Headlines**: Plus Jakarta Sans (400-800 weight)
- **Body/Labels**: Inter (400-600 weight)
- Sizing: Display 3.5rem, H1 5rem (web), H2 2xl, Body base, Label 10px uppercase tracking-widest

### Iconography

- Google Material Symbols Outlined
- Variable font settings: FILL 0/1, wght 300-400, GRAD 0, opsz 24

### Key UI Patterns

- **Glassmorphism**: `rgba(r,g,b, 0.08-0.15)` + `backdrop-filter: blur(20px)` + subtle border
- **Glow effects**: `box-shadow: 0 0 Npx rgba(107,216,203, 0.3-0.6)`, `text-shadow`
- **Card radii**: 1.5rem (large cards), xl (medium), lg (small), full (chips/pills)
- **Transitions**: 200-500ms, ease-in-out, scale on active (0.95)

---

## 3. Stack Recommendation

### Primary Recommendation: **Next.js + React Native (Expo)**

This is a **two-app monorepo** approach with maximum shared logic.

```
fivo/
  apps/
    web/          # Next.js 15 (App Router)
    mobile/       # Expo (React Native)
  packages/
    ui/           # Shared design tokens, types, hooks
    api/          # Shared API client, types, data fetching
    store/        # Shared state management
```

### Why This Stack

| Concern | Choice | Rationale |
|---------|--------|-----------|
| **Web Framework** | **Next.js 15 (App Router)** | SSR for SEO (landing pages), RSC for performance, file-based routing, middleware for auth |
| **Mobile Framework** | **Expo (SDK 52+)** | Near-native performance, OTA updates, Expo Router for file-based routing, great DX |
| **Styling (Web)** | **Tailwind CSS v4** | Designs are already built in Tailwind; 1:1 translation from HTML mockups; utility-first matches the token system |
| **Styling (Mobile)** | **NativeWind v4** | Tailwind for React Native; shares the same design token config as web |
| **Component Library** | **Custom (no UI lib)** | Designs are highly custom (glassmorphism, glow, M3 tokens); a library like shadcn would fight the design system |
| **Charts** | **Recharts (web)** + **Victory Native (mobile)** | Recharts for SVG charts on web (spending trends, donut, bar); Victory Native for RN charts |
| **State Management** | **Zustand** | Lightweight, works in both web and RN, simple API for financial data state |
| **Data Fetching** | **TanStack Query v5** | Caching, background refetch, optimistic updates for transactions; works on both platforms |
| **Voice Input** | **Web Speech API (web)** + **expo-speech / expo-av (mobile)** | Browser-native STT for web; Expo modules for native microphone access and speech recognition |
| **AI Chat** | **Vercel AI SDK** | Streaming chat responses, tool calling UI, works with Next.js out of the box |
| **Animations** | **Framer Motion (web)** + **Reanimated 3 (mobile)** | Waveform visualizations, page transitions, micro-interactions |
| **Monorepo** | **Turborepo** | Shared packages, parallel builds, caching |
| **Package Manager** | **pnpm** | Fast, disk efficient, workspace protocol |
| **TypeScript** | **Yes (strict)** | Full type safety across the monorepo |

### Alternative Considered: Expo Web (Single Codebase)

| Pro | Con |
|-----|-----|
| Single codebase for web + mobile | Web output is not SSR-friendly (SPA only) |
| Share 100% of components | Tailwind classes from designs can't be used directly (need StyleSheet translation) |
| Simpler deployment | Web performance and SEO suffer compared to Next.js |
| | Chart libraries for RN web are limited |

**Verdict**: The designs already exist as pixel-perfect Tailwind HTML. Using Next.js lets us translate them almost 1:1. The mobile app benefits from true native performance via Expo. The monorepo shares all business logic.

---

## 4. Shared Packages Detail

### `packages/ui` - Design Tokens & Types

```typescript
// tokens.ts - shared between web Tailwind config and NativeWind config
export const colors = {
  primary: '#6BD8CB',
  primaryContainer: '#29A195',
  background: '#131318',
  surface: '#131318',
  surfaceContainer: '#1F1F24',
  // ... all M3 tokens
}

export const typography = {
  headline: 'Plus Jakarta Sans',
  body: 'Inter',
}
```

### `packages/api` - API Client & Types

```typescript
// Shared types for transactions, analytics, chat messages
// TanStack Query hooks that work on both platforms
// API client (fetch-based, works everywhere)
```

### `packages/store` - Zustand Stores

```typescript
// Auth store, transaction filters, voice recording state
// Works identically on web and mobile
```

---

## 5. Screen-by-Screen Implementation Approach

### 5.1 Dashboard / Home

**Web**:
- Side nav component (fixed 264px, collapsible)
- Voice input hero bar with `Cmd+K` shortcut listener
- 12-column CSS grid: 8-col financial snapshot + 4-col AI insights
- Recharts `<AreaChart>` for sparkline
- Recent activity as a `<table>` with hover states

**Mobile**:
- Bottom tab navigator (Expo Router tabs)
- Center FAB mic button (absolute positioned, -top-6)
- Net worth hero with large display text
- 2-column grid for income/expense bento cards
- FlatList for recent transactions

### 5.2 Transactions / History

**Web**:
- Top search bar in header area
- Filter chip row with "Advanced Filters" dropdown
- Date-grouped transaction list with divider lines
- Each row: icon (colored bg) + details + payment tag + amount + running balance
- AI insight bento card (8-col + 4-col grid)

**Mobile**:
- Sticky search bar below header
- Horizontal scrollable filter chips
- SectionList grouped by date
- Swipe actions on rows (edit/delete)

### 5.3 AI Chat / Assistant

**Web**:
- Full-height chat canvas with custom scrollbar
- User messages: right-aligned, primary-container bg, rounded-tr-none
- AI messages: left-aligned with avatar icon, surface-container-low bg, rounded-tl-none
- Inline chart components within AI message bubbles
- Pinned input bar at bottom with attachment + mic button
- Streaming text rendering via Vercel AI SDK

**Mobile**:
- Similar chat layout adapted for mobile widths
- Input bar fixed above bottom nav
- Mic button in input triggers voice recording bottom sheet

### 5.4 Analytics

**Web**:
- 3-column summary card grid
- 5-column grid: 3-col spending trend (Recharts AreaChart) + 2-col donut (Recharts PieChart)
- 2-column grid: top spending (progress bars) + budget vs actual (grouped BarChart)
- AI insights section with gradient border card

**Mobile**:
- Single-column stacked layout
- Donut chart with inline legend (5-col grid on md breakpoint)
- Glassmorphism AI insight card
- Category list with progress bars

### 5.5 Voice Recording

**Web**:
- Full-screen modal overlay (`fixed inset-0 z-50`)
- Dark scrim with backdrop blur
- Animated waveform bars (Framer Motion, oscillating heights)
- Real-time transcription text with highlighted entities
- Large orbital mic button with glow ring animations

**Mobile**:
- Bottom sheet (react-native-bottom-sheet)
- Drag handle at top, close button
- Same waveform visualization (Reanimated 3)
- Pulsing mic button with layered glow rings
- Haptic feedback on tap

---

## 6. Voice Input Architecture

```
[User speaks]
  --> Web: Web Speech API (SpeechRecognition) / Mobile: expo-speech + native STT
  --> Real-time transcript displayed in UI
  --> On finish: transcript sent to backend AI
  --> AI processes intent (add expense, query data, etc.)
  --> Response streamed back via Vercel AI SDK
  --> UI renders response in chat or executes action
```

Key considerations:
- Web Speech API has good Chrome support; for Safari/Firefox, consider a fallback to Deepgram or Whisper API
- Mobile: Use `expo-av` for audio recording, send to backend for Whisper transcription, or use platform-native STT
- Waveform visualization: use `AnalyserNode` (Web Audio API) on web, audio metering on mobile

---

## 7. Navigation Architecture

### Web (Next.js App Router)

```
app/
  (auth)/
    login/
    signup/
  (dashboard)/
    layout.tsx        # Side nav + top nav wrapper
    page.tsx          # Dashboard/Home
    transactions/
      page.tsx
    assistant/
      page.tsx
    analytics/
      page.tsx
```

### Mobile (Expo Router - Tab Layout)

```
app/
  (auth)/
    login.tsx
    signup.tsx
  (tabs)/
    _layout.tsx       # Bottom tab navigator with center FAB
    index.tsx         # Dashboard/Home
    assistant.tsx     # AI Chat
    transactions.tsx  # History
    analytics.tsx     # Analytics
  voice-input.tsx     # Modal/Bottom sheet
```

---

## 8. Key Technical Decisions

### Why NOT Flutter/Dart
- Designs are in HTML/Tailwind; translating to Flutter widgets is a complete rewrite
- Team likely has JS/TS expertise (based on the design tooling used)
- Web output from Flutter is heavy and not SEO-friendly

### Why NOT a Single SPA (React + Capacitor)
- Capacitor wraps a WebView; voice/audio APIs are less reliable
- No native navigation feel on mobile
- Performance gap for animations and scrolling

### Why Custom Components Over shadcn/Radix
- The design system is M3-inspired with unique glassmorphism, glow effects, and custom color tokens
- shadcn's design language (neutral/zinc) would require heavy overriding
- Building from scratch is faster when designs are this specific

### Why Zustand Over Redux
- Simpler API, less boilerplate
- Works out of the box with React and React Native
- Financial data state is relatively straightforward (not deeply nested)

---

## 9. Build & Dev Tooling

| Tool | Purpose |
|------|---------|
| **Turborepo** | Monorepo orchestration, build caching |
| **pnpm** | Package management with workspaces |
| **Biome** | Linting + formatting (faster than ESLint + Prettier) |
| **TypeScript 5.5+** | Strict mode across all packages |
| **Storybook** | Component development and documentation (web) |
| **Expo Dev Client** | Custom dev builds for native modules |

---

## 10. Implementation Phases

### Phase 1: Foundation
- [ ] Initialize Turborepo monorepo with pnpm workspaces
- [ ] Set up Next.js 15 app with App Router
- [ ] Set up Expo app with Expo Router
- [ ] Create `packages/ui` with shared design tokens
- [ ] Configure Tailwind v4 (web) and NativeWind v4 (mobile) with shared tokens
- [ ] Load fonts (Plus Jakarta Sans, Inter, Material Symbols)

### Phase 2: Shell & Navigation
- [ ] Web: Side navigation component with active states
- [ ] Web: Top navigation bar with search, notifications, profile
- [ ] Mobile: Bottom tab navigator with center FAB mic button
- [ ] Mobile: Top app bar with settings and profile
- [ ] Routing structure for both platforms

### Phase 3: Dashboard / Home Screen
- [ ] Web: Voice input hero bar
- [ ] Web: Financial snapshot (balance, sparkline, income/expense cards)
- [ ] Web: AI insight sidebar card + spending pattern
- [ ] Web: Recent activity table
- [ ] Mobile: Net worth hero section
- [ ] Mobile: Income/Expense bento cards
- [ ] Mobile: Recent activity list

### Phase 4: Transactions / History
- [ ] Shared: Transaction list item component
- [ ] Web: Search + filter bar with advanced filters
- [ ] Web: Date-grouped transaction table with payment method tags
- [ ] Web: AI insight bento + export card
- [ ] Mobile: Search bar + horizontal filter chips
- [ ] Mobile: SectionList grouped by date

### Phase 5: AI Chat / Assistant
- [ ] Shared: Chat message types and store
- [ ] Web: Chat canvas with message bubbles
- [ ] Web: Inline chart components for AI responses
- [ ] Web: Pinned input bar with mic trigger
- [ ] Mobile: Chat UI adapted for mobile
- [ ] Mobile: Input bar above bottom nav
- [ ] Integrate Vercel AI SDK for streaming responses

### Phase 6: Analytics
- [ ] Web: Summary cards grid
- [ ] Web: Spending trend chart (Recharts)
- [ ] Web: Category donut chart (Recharts)
- [ ] Web: Top spending + budget vs actual
- [ ] Web: AI insights engine section
- [ ] Mobile: Donut chart + legend
- [ ] Mobile: AI insight glassmorphism card
- [ ] Mobile: Category list with progress bars

### Phase 7: Voice Input
- [ ] Web: Full-screen voice modal overlay
- [ ] Web: Waveform visualization (Web Audio API + Framer Motion)
- [ ] Web: Real-time transcription display
- [ ] Mobile: Voice recording bottom sheet
- [ ] Mobile: Waveform animation (Reanimated 3)
- [ ] Mobile: Haptic feedback integration
- [ ] Speech-to-text integration (Web Speech API / native STT)

### Phase 8: Polish & Integration
- [ ] Micro-interactions and transitions
- [ ] Error states and loading skeletons
- [ ] Offline support (TanStack Query persistence)
- [ ] Accessibility (ARIA, screen reader, keyboard nav)
- [ ] Performance optimization (RSC, lazy loading, code splitting)

---

## 11. Dependencies Summary

### Web (`apps/web`)
```json
{
  "next": "^15",
  "react": "^19",
  "tailwindcss": "^4",
  "framer-motion": "^12",
  "recharts": "^2",
  "@tanstack/react-query": "^5",
  "zustand": "^5",
  "ai": "^4"
}
```

### Mobile (`apps/mobile`)
```json
{
  "expo": "~52",
  "expo-router": "~4",
  "nativewind": "^4",
  "react-native-reanimated": "^3",
  "@gorhom/bottom-sheet": "^5",
  "victory-native": "^41",
  "@tanstack/react-query": "^5",
  "zustand": "^5",
  "expo-av": "~15"
}
```

### Shared (`packages/*`)
```json
{
  "typescript": "^5.5",
  "zod": "^3"
}
```

---

## 12. Comparative Analysis: Next.js + Expo vs Flutter

### Head-to-Head Comparison

| Dimension | Next.js + Expo (Recommended) | Flutter (Dart) |
|-----------|------------------------------|----------------|
| **Language** | TypeScript / JavaScript | Dart |
| **Single Codebase?** | No — monorepo with 2 apps sharing packages | Yes — one codebase for iOS, Android, Web, Desktop |
| **Code Sharing** | ~60-70% shared (types, state, API, hooks). UI is platform-specific | ~90-95% shared. Platform checks for the remaining 5-10% |
| **Web Output Quality** | Native DOM, SSR, SEO-friendly, fast FCP | Canvas-based (CanvasKit) or DOM-based (HTML renderer). Neither is SEO-friendly. Heavy initial bundle (~2-3MB) |
| **Mobile Native Feel** | Expo compiles to true native views (UIKit/Jetpack Compose bridge) | Flutter renders via Skia/Impeller — pixel-identical on all platforms but does NOT use native platform widgets |
| **Design Translation Effort** | **Low** — designs are already Tailwind HTML; near 1:1 copy for web. Mobile needs NativeWind translation | **High** — every Tailwind class must be manually translated to Flutter `Widget` + `BoxDecoration` + `TextStyle`. No automated path |
| **Styling System** | Tailwind (utility-first CSS) — matches existing designs | Widget tree + ThemeData. No CSS equivalent. Every `backdrop-filter: blur()`, `box-shadow`, gradient must be rebuilt with `BackdropFilter`, `BoxShadow`, `LinearGradient` widgets |
| **Glassmorphism (key design pattern)** | `backdrop-filter: blur(20px)` — one CSS line, works natively | `BackdropFilter` widget + `ClipRRect` + `ImageFilter.blur()`. More verbose, and **web performance is poor** for backdrop blur on Canvas renderer |
| **Charts** | Recharts (web, mature, SVG), Victory Native (mobile, Skia) | fl_chart or syncfusion_flutter_charts. Good but fewer options than JS ecosystem |
| **Voice / Audio** | Web Speech API (browser-native), expo-av (native) | speech_to_text package (wraps native APIs). Works but less mature than expo-av |
| **AI Chat Streaming** | Vercel AI SDK — first-class Next.js integration, built for streaming | No equivalent. Must build SSE/WebSocket parsing manually or use a generic HTTP client |
| **Animation** | Framer Motion (web, declarative), Reanimated 3 (mobile, 60fps on UI thread) | Built-in animation system (AnimationController, Hero, implicit animations). Very powerful, runs on Impeller engine |
| **State Management** | Zustand (lightweight, same API on both platforms) | Riverpod, Bloc, or Provider. All mature, Riverpod being the modern choice |
| **Navigation** | File-based routing on both (Next.js App Router + Expo Router) | GoRouter or auto_route. Manual route definitions |
| **Hot Reload** | Fast Refresh (React) + Expo hot reload | Stateful Hot Reload — Flutter's crown jewel, extremely fast |
| **Bundle Size (Web)** | ~80-150KB initial JS (Next.js with code splitting) | ~2-3MB (CanvasKit) or ~1.5MB (HTML renderer). Significantly larger |
| **SEO** | Full SSR/SSG with Next.js — great for landing pages, marketing | No SSR. Canvas-rendered content is invisible to crawlers |
| **Accessibility (Web)** | Native DOM elements, ARIA attributes, screen readers work natively | Canvas-based rendering requires `Semantics` widget tree overlay. Harder to get right |
| **Desktop** | Next.js in browser (progressive web app) or Electron/Tauri wrap | Native desktop via Flutter desktop (Windows, macOS, Linux). True compiled binaries |
| **Ecosystem Size** | npm: 2.5M+ packages | pub.dev: ~45K packages. Much smaller but growing |
| **Hiring / Team** | Larger JS/TS talent pool | Smaller Dart talent pool, though growing rapidly |

### Fivo-Specific Analysis

#### Where Flutter Would Win

1. **True single codebase**: One set of widgets for iOS, Android, Web, and Desktop. No need to maintain separate web and mobile UI components.

2. **Pixel-perfect consistency**: Flutter paints its own pixels via Skia/Impeller. The Analytics donut chart, waveform bars, and glassmorphism cards would look _byte-identical_ on every platform.

3. **Animation performance**: Flutter's animation system is built-in and runs on the GPU. The voice recording waveform and pulsing mic button animations would be trivially smooth without additional libraries.

4. **Desktop app**: If Fivo needs a true native desktop app (not browser-based), Flutter compiles to macOS/Windows/Linux binaries out of the box.

#### Where Flutter Would Lose (for Fivo specifically)

1. **Design translation cost is the biggest issue**: You have 10 pixel-perfect HTML/Tailwind design files. With Next.js, the web version is essentially a copy-paste + componentization job. With Flutter, every single design must be rebuilt from scratch:

   ```
   // Tailwind (current designs — works directly in Next.js):
   <div class="bg-surface-container rounded-xl p-5 space-y-3 backdrop-blur-xl">

   // Flutter equivalent (must be written from scratch):
   Container(
     padding: EdgeInsets.all(20),
     decoration: BoxDecoration(
       color: AppColors.surfaceContainer,
       borderRadius: BorderRadius.circular(12),
     ),
     child: ClipRRect(
       borderRadius: BorderRadius.circular(12),
       child: BackdropFilter(
         filter: ImageFilter.blur(sigmaX: 20, sigmaY: 20),
         child: Column(
           crossAxisAlignment: CrossAxisAlignment.start,
           children: [...],
         ),
       ),
     ),
   )
   ```

   This applies to **every component across all 10 screens**. Rough estimate: 3-4x more initial UI development effort.

2. **Web performance gap**: Fivo's web dashboard has complex layouts (12-column grids, glassmorphism, custom scrollbars, hover states). Flutter web renders these via Canvas, which means:
   - No native CSS hover states (must be handled in Dart)
   - No native scrollbar styling
   - No `backdrop-filter` CSS — must use Dart `BackdropFilter` which tanks Canvas web performance
   - Text rendering is noticeably different from native browser text
   - Users can't right-click, select text naturally, or use browser extensions

3. **AI streaming integration**: Vercel AI SDK gives you streaming chat responses with zero config in Next.js. In Flutter, you'd need to manually handle SSE streams, parse partial JSON, and build a streaming text widget. This is the core of the AI Chat screen.

4. **SEO dead zone**: If Fivo ever needs a marketing site, blog, or public-facing pages, Flutter web cannot do SSR. You'd need a separate Next.js site anyway, doubling your web infrastructure.

5. **Voice input ecosystem**: `expo-av` and Web Speech API are battle-tested. Flutter's `speech_to_text` package works but has more edge cases on web, and audio waveform visualization requires manual FFT processing.

### Decision Matrix (Scored 1-5, higher = better for Fivo)

| Criteria | Weight | Next.js + Expo | Flutter | Notes |
|----------|--------|:-:|:-:|-------|
| Design-to-code speed | 25% | **5** | 2 | Existing Tailwind designs = near-zero translation for web |
| Web performance | 20% | **5** | 2 | Native DOM vs Canvas. Glassmorphism kills Flutter web perf |
| Mobile native feel | 15% | 4 | **5** | Flutter's Impeller is slightly smoother than RN bridge |
| Code sharing | 10% | 3 | **5** | Flutter wins on single codebase |
| AI/Voice ecosystem | 15% | **5** | 3 | Vercel AI SDK, Web Speech API, expo-av are best-in-class |
| Maintainability | 10% | 4 | **4** | Tie — both have good tooling |
| Hiring pool | 5% | **5** | 3 | JS/TS devs are more available |
| **Weighted Total** | | **4.55** | **3.05** | |

### Final Verdict

**Next.js + Expo is the clear winner for Fivo** because:

1. The designs already exist as Tailwind HTML — this alone saves weeks of development time on the web side
2. The web app is a primary platform (desktop dashboard), and Flutter's web output is not production-grade for a data-heavy financial dashboard with glassmorphism
3. The AI chat feature with streaming responses is a core differentiator, and Vercel AI SDK is purpose-built for this
4. Voice input has better browser-native support via Web Speech API

**When would Flutter be the better choice?**
- If you were starting from Figma (not HTML/Tailwind) designs
- If mobile was the only platform (no desktop web dashboard)
- If you needed true native desktop apps (macOS/Windows binaries)
- If the team was already proficient in Dart
- If the design was simpler (no glassmorphism, no complex grids, no streaming AI chat)
