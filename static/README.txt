QUESTION ME (Q me) - FRONTEND ASSETS
====================================
css/qme.css              The single design system (five-colour palette, responsive layout, components)
js/qme.js                Shared helpers: API client with CSRF token, toasts, dialogs, navigation
js/charts.js             Small dependency-free SVG chart library (bar, line, donut) with tooltips
js/auth.js               Sign-in and Create Your Account pages
js/consent.js            Parental consent screens (student pending page, guardian page, withdrawal)
js/student-pages.js      Dashboard, Level Trail, Mock Tests list, goals page
js/test.js               Test screen (the server owns question order, timer deadline and scoring)
js/result.js             Result and answer review
js/progress.js           Progress page, profile editing and the Notifications panel
js/calendar.js           Activity calendar
js/feedback.js           Feedback form
js/admin-*.js            Administrator interface (core, content, insights, team, login, member profile)
downloads/               Question_Bank_Demo.pdf (20 sample questions) and the matching importable CSV

No question or answer data lives here: questions are stored in the server database and the correct
answers are only sent to the browser after a test has been submitted.
