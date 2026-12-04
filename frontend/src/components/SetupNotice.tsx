import { AlertCircle } from "lucide-react";

import { SUPABASE_SETUP_MESSAGE } from "@/lib/supabase";

export default function SetupNotice() {
  return (
    <div className="setup-notice" role="status">
      <AlertCircle size={20} aria-hidden="true" />
      <div>
        <strong>Authentication setup required</strong>
        <p>{SUPABASE_SETUP_MESSAGE}</p>
      </div>
    </div>
  );
}
