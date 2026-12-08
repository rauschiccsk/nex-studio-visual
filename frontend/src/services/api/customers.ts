import api from "../api";
import type {
  CustomerCreate,
  CustomerRead,
  CustomerSettingsContract,
  CustomerUpdate,
  ProdMachine,
} from "../../types/customer";

/** DEV-274: the machines a customer's PROD may run on, for the choice on the customer form. */
export function listProdMachines(): Promise<ProdMachine[]> {
  return api.get<ProdMachine[]>("/prod-machines");
}

/** DEV-72: what the project asks of each customer — the settings its `.env.example` marks. */
export function getCustomerSettingsContract(slug: string): Promise<CustomerSettingsContract> {
  return api.get<CustomerSettingsContract>(`/projects/${slug}/customer-settings`);
}

/** List a project's customers (newest first). Project-scoped by slug. */
export function listCustomers(slug: string): Promise<CustomerRead[]> {
  return api.get<CustomerRead[]>(`/projects/${slug}/customers`);
}

/** Register a customer through the form (design §3.2). `ri` role only.
 *  A supplied `secret` goes to the credentials store and is never echoed back. */
export function createCustomer(slug: string, data: CustomerCreate): Promise<CustomerRead> {
  return api.post<CustomerRead>(`/projects/${slug}/customers`, data);
}

/** Partial update / secret rotation. `ri` role only. */
export function updateCustomer(customerId: string, data: CustomerUpdate): Promise<CustomerRead> {
  return api.patch<CustomerRead>(`/customers/${customerId}`, data);
}

export function deleteCustomer(customerId: string): Promise<void> {
  return api.delete(`/customers/${customerId}`);
}

/** DEV-437 — one stored secret of the customer, for the eye on the customer card. The Administrator only; the cockpit
 * records who saw which secret and when. */
export function revealCustomerSecret(customerId: string, key: string): Promise<{ key: string; value: string }> {
  return api.get<{ key: string; value: string }>(`/customers/${customerId}/secrets/${encodeURIComponent(key)}`);
}

/** DEV-673 — one setting of Dedo's proposal: its name in the app's words, today's value and the proposed one. */
interface DedoSettingsProposalItem {
  key: string;
  label: string;
  current: string;
  proposed: string;
}

/** DEV-673 — values of the customer's settings Dedo proposes; the Manažér takes them with one click or not. */
export interface DedoSettingsProposal {
  id: string;
  customer_id: string;
  created_at: string;
  items: DedoSettingsProposalItem[];
}

/** DEV-673 — the open proposal, or `null` when Dedo proposes nothing for the customer. */
export function getDedoSettingsProposal(customerId: string): Promise<DedoSettingsProposal | null> {
  return api.get<DedoSettingsProposal | null>(`/customers/${customerId}/dedo-settings-proposal`);
}

/** DEV-673 — „Použiť“: the values join the customer's settings; the answer is the customer as it is now. */
export function applyDedoSettingsProposal(customerId: string, proposalId: string): Promise<CustomerRead> {
  return api.post<CustomerRead>(`/customers/${customerId}/dedo-settings-proposal/apply`, { proposal_id: proposalId });
}

/** DEV-673 — „Zamietnuť“: nothing of the customer changes. */
export function rejectDedoSettingsProposal(customerId: string, proposalId: string): Promise<void> {
  return api.post(`/customers/${customerId}/dedo-settings-proposal/reject`, { proposal_id: proposalId });
}
