# ClaimShield Frontend

React + Vite + TypeScript + Tailwind single-page UI for the ClaimShield gateway.

```bash
npm install
npm run dev      # http://localhost:5173, proxies /v1 and /health to http://localhost:8000
npm run build    # type-check and production bundle in dist/
```

Set `VITE_GATEWAY_URL` to use a gateway on another address.

- `src/index.css`: light and dark theme tokens, shared component classes, 3D scene animations
- `src/i18n/locales/`: English, Telugu and Hindi text. `en.ts` defines the keys; a key missing from `te.ts` or `hi.ts` fails the build
- `src/i18n/serverText.ts`: translations of the English text the gateway returns. Add new backend messages here; unknown text is shown as received
- `src/i18n/appealLetter.ts`: the gateway's template letter in each language. Keep it in step with `safe_fallback_appeal_draft`
- `src/hooks/useTheme.ts`: theme toggle (saved in `localStorage`, follows the OS until changed)
- `src/components/ui/`: shared pieces such as the logo, sliding segmented control, stat cells and alert banner
- `src/components/hero/`: the 3D hero scene
- `src/components/workspace/`: upload, progress and audit results
- `src/components/governance/`: human review queue and kill switch
