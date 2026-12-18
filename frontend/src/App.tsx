import { Route, Routes } from "react-router-dom";

import { DetailPage } from "./detail/DetailPage";
import { Layout } from "./shared/Layout";
import { NotFoundPage } from "./shared/NotFoundPage";
import { StartPage } from "./start/StartPage";

// The two addresses are fixed in contracts/README.md, section 5.
export function App() {
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<StartPage />} />
        <Route path="/satellite/:norad" element={<DetailPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </Layout>
  );
}
