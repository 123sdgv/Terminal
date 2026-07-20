# v4 frontend backend integration step3 fix2

Fixes `GET /api/conversations?limit=50` returning 405 by adding an exact GET route for `/api/conversations`.

No UI changes.
