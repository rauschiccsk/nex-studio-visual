import AppLayout from "./AppLayout";
import UatTesterLayout from "./UatTesterLayout";
import { useAuthStore } from "@/store/authStore";
import { isUatTester } from "@/services/permissions";

/** DEV-769 — a „UAT tester“ account gets the UAT tests alone; everyone else the cockpit. The backend refuses a tester
 *  everything else anyway — the cockpit's pages, drawn for it, would only fill with refusals. */
export default function AccountLayout() {
  const tester = useAuthStore((s) => isUatTester(s.user));
  return tester ? <UatTesterLayout /> : <AppLayout />;
}
