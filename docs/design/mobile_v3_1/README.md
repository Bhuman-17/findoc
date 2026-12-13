# FinDoc Mobile v3.1 (simple) design reference
Canvas: https://claude.ai/artifact/XMNLGzsmx8XkfF8mdCBSoV
Changed in v3.1: Main (Ask home), AskAnswer (dark), AskAnswerLight (new), Markets, Board, Portfolio, More.
Unchanged from v3: Splash, SignIn, History, BoardMemo, Compare, Reports, ReviewQueue, AdminSLO.

Rules: one job per tab, one primary button per screen, no bordered cards around text, 20 px page margin,
44 px touch targets, body text 16-16.5 px.
Ask = chat thread: user bubble #2F6FE8 with WHITE text (also set -webkit-text-fill-color for iOS Safari) in
both themes; Fin's answer = plain text on the page; one row: "Sources · n" chip + copy/evidence/how icons;
follow-ups = one horizontal scrolling row; composer = one pill (+ menu holds files/scope/voice, input, send).
Composer input text colour must be the theme text colour (with -webkit-text-fill-color) in both themes.
Headers: title + max two ghost icons; avatar/profile lives in More.
Dark tokens: bg #070D1A, surface #0F1A2E, surface-2 #16243F, text #F1F5FB, muted #93A3BD, teal #2DD4BF.
Light tokens: bg #F4F6FA, surface #FFFFFF, surface-2 #E8EDF5, text #0B1428, muted #5A6A82, teal icons #0E8C7C.
