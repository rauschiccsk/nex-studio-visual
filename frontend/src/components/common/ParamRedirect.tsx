// DEV-561 — an old address that carries a parameter goes on to its new place with the same parameter (the Nápady of
// /napady/<id> are the Projektant of /projektant/<id>). The router's Navigate cannot fill in a parameter by itself.
import { Navigate, useParams } from "react-router-dom";

export default function ParamRedirect({ to }: { to: string }) {
  const params = useParams();
  const target = to.replace(/:(\w+)/g, (_m, name: string) => encodeURIComponent(params[name] ?? ""));
  return <Navigate to={target} replace />;
}
