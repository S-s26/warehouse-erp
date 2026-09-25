# Frontend Design & Logic (React.js)

While the backend handles data integrity and security, the frontend is responsible for the user experience (UX), state management, role-based routing, and real-time updates.

## 1. Tech Stack Recommendations
*   **Framework:** React.js (or Next.js)
*   **Styling:** Tailwind CSS (for rapid, responsive UI)
*   **State Management:** Zustand or Redux Toolkit (for storing user session, roles, and cart state)
*   **API Client:** Axios (with interceptors for JWT tokens)
*   **Routing:** React Router DOM

---

## 2. Global Logic & State Management

### A. JWT Authentication & Axios Interceptors
*   **Logic:** When the user logs in, the backend returns an Access Token and a Refresh Token.
*   **Storage:** Store the tokens securely. 
*   **Axios Interceptor:** Create an interceptor that automatically attaches `Authorization: Bearer <token>` to every outgoing API request. 
*   **Silent Refresh:** If an API request returns `401 Unauthorized` (token expired), the interceptor should automatically pause the request, call the backend refresh token API, get a new token, and retry the failed request without the user even noticing.

### B. Role-Based Route Protection (Protected Routes)
*   **Logic:** Create a custom wrapper component `<ProtectedRoute allowedRoles={['ADMIN', 'WAREHOUSE_MANAGER']}>`.
*   **Flow:** When a user navigates to a URL (e.g., `/reports`), the component checks their role in the global state. If their role is `PICKER`, it instantly redirects them to the `/scanner` page, preventing unauthorized UI access.

---

## 3. UI Modules & Component Logic

### Module 1: The Mobile Scanner App (For 'PICKER' Role)
**Target Device:** Mobile/Tablet (Built as a Progressive Web App - PWA)
*   **Route:** `/scanner`
*   **UI Layout:** A very simple, large input field in the center of the screen, or a camera view.
*   **Core Logic (The Scanner):**
    *   Physical hardware barcode scanners act exactly like keyboards. They "type" the SKU rapidly and automatically press "Enter".
    *   **React State:** Keep an input field with `autoFocus={true}` always active on the screen.
    *   **Event Handler:** Use `onKeyDown`. If the key pressed is `Enter`, prevent default form submission, read the input value, and trigger the Axios `POST /api/orders/pack/` request.
    *   **Debounce/Throttling:** Ensure that if the scanner glitches and scans twice in 200ms, React only makes ONE API call to the backend.
    *   **Audio Feedback:** Play a green "Beep" sound on success, and a red "Buzzer" sound on failure (e.g., "Wrong Item Scanned"), so the worker doesn't have to look at the screen constantly.

### Module 2: The Pending Orders Dashboard (For 'PICKER' & 'MANAGER')
**Target Device:** Tablet/Desktop
*   **Route:** `/orders/pending`
*   **UI Layout:** A Kanban-style board or a live table showing orders in `PAID` status that need to be packed.
*   **Core Logic (Live Updates):**
    *   To keep the dashboard updated without forcing the user to press "Refresh", implement **Polling** (using React Query to fetch the list every 10 seconds) or connect to Django Channels via **WebSockets** so the list updates instantly the second a customer pays.
    *   When a Picker clicks "Start Packing" on an order, update the UI to lock that order on the screen, so another Picker sitting across the warehouse doesn't try to pack the same box.

### Module 3: Checkout Page (For 'CUSTOMER' Role)
**Target Device:** Desktop/Mobile
*   **Route:** `/checkout`
*   **UI Layout:** Standard e-commerce cart review, shipping address selection, and payment button.
*   **Core Logic:**
    *   **Double-Click Prevention:** When "Place Order" is clicked, disable the button immediately. If you don't, users will double-click it, which causes double-charging or triggers the backend concurrency lock unnecessarily.
    *   **Handling Race Conditions in UI:** Show a loading spinner. If the backend returns `400 Insufficient Stock` (because someone else bought the last item 1 second before them), catch that Axios error and show a friendly UI Modal: *"Sorry, this item just went out of stock!"* and automatically remove it from their cart state.

---

## 4. Frontend Validation (Fail Fast)
Even though the backend is secure, the frontend must validate data to save unnecessary API calls and provide instant feedback to the user:
*   **Forms:** Use `React Hook Form` combined with `Yup` or `Zod` to ensure emails are properly formatted, phone numbers have 10 digits, and required fields are filled *before* hitting the backend.
*   **Quantity Checks:** In the shopping cart, the `<input type="number">` max attribute should be tied to the current stock level fetched from the API, so a user physically cannot type "50" if only 5 exist.
