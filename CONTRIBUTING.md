# Contributing

Thanks for your interest in CampusAI!

## How to Contribute

1. Fork the repository
2. Create a feature branch (git checkout -b feature/amazing)
3. Commit your changes (git commit -m "Add amazing feature")
4. Push to the branch (git push origin feature/amazing)
5. Open a Pull Request

## Guidelines

- Keep code style consistent with existing files
- Add smoke tests for new API endpoints
- Use the shared pearl background, navigation and design tokens in `frontend/css/pearl-system.css` for both clients. After changing the React timeline, run `npm ci` and `npm run build` in `frontend/`, then rebuild the Android and Windows packages.
- Run the corresponding C exercise when changing its implementation in `c_lib/`.
- Run `python backend/tests/smoke_test.py` and `python backend/tests/test_daily_reports.py` from the repository root before submitting.
