// The frame around every page: the header with the two links, and the area below
// it where the current page is drawn. Which page is drawn depends on the web
// address, as listed in <Routes>.
//
// The pages themselves are in the pages/ folder.

import { Link, NavLink, Route, Routes } from "react-router";
import { ClaimPage } from "./pages/ClaimPage";
import { InstructionsPage } from "./pages/InstructionsPage";
import { QueuePage } from "./pages/QueuePage";

export function App() {
  return (
    <>
      <header className="header">
        <Link to="/" className="brand">
          UnderCover <span className="tagline">claims pilot</span>
        </Link>
        <nav className="nav" aria-label="Main">
          <NavLink to="/" end>
            Queue
          </NavLink>
          <NavLink to="/instructions">Instructions</NavLink>
        </nav>
      </header>
      <main className="page">
        {/* One Route per page. :claimId is a placeholder, so /claims/CLM-1001 draws ClaimPage with claimId = CLM-1001. */}
        <Routes>
          <Route path="/" element={<QueuePage />} />
          <Route path="/claims/:claimId" element={<ClaimPage />} />
          <Route path="/instructions" element={<InstructionsPage />} />
          <Route path="*" element={<p className="message">Page not found</p>} />
        </Routes>
      </main>
    </>
  );
}
