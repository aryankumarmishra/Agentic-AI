import { Orbit } from "lucide-react";
import Link from "next/link";

export function Brand() {
  return <Link href="/" className="brand" aria-label="NEXUS AI home">
    <span className="brand-mark"><Orbit size={23} strokeWidth={1.8} /></span>
    <span>NEXUS<span className="brand-ai"> AI</span></span>
  </Link>;
}
