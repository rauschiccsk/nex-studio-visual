// DEV-702, DEV-1135 — the one link that opens an app's address from the cockpit: in the app's own tab, so that a second
// opening brings the tab opened before forward instead of opening another (lib/appTab). Every link to an installed app
// is this component; 30.12.2026 the customer's row on the UAT and PROD page still had a plain ``target="_blank"`` link
// and three clicks opened three tabs of NEX Manager.
import type { ReactNode } from "react";

import { appTabName, openInAppTab } from "@/lib/appTab";

export default function AppTabLink({
  url,
  className,
  title,
  children,
}: {
  url: string;
  className?: string;
  title?: string;
  children: ReactNode;
}) {
  return (
    <a
      href={url}
      target={appTabName(url)}
      onClick={(e) => {
        e.preventDefault();
        void openInAppTab(url);
      }}
      title={title}
      className={className}
    >
      {children}
    </a>
  );
}
