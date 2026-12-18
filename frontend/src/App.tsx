import { Route, Routes } from "react-router-dom";

import { DetailPage } from "./detail/DetailPage";
import { Layout } from "./shared/Layout";
import { NotFoundPage } from "./shared/NotFoundPage";
import { StyleGuidePage } from "./shared/StyleGuidePage";
import { StartPage } from "./start/StartPage";

// The two addresses of the product are fixed in contracts/README.md,
// section 5. /styleguide shows the shared pieces to the people who build
// pages. Nothing links to it.
export function App() {
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<StartPage />} />
        <Route path="/satellite/:norad" element={<DetailPage />} />
        <Route path="/styleguide" element={<StyleGuidePage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </Layout>
  );
}
