"use client";

import Image from "next/image";
import { motion, useMotionValue, useReducedMotion, useSpring } from "framer-motion";
import { Activity, Box, Cpu } from "lucide-react";

export function HeroCore() {
  const x = useMotionValue(0);
  const y = useMotionValue(0);
  const fx = useSpring(x, { stiffness: 90, damping: 20 });
  const fy = useSpring(y, { stiffness: 90, damping: 20 });
  const reduced = useReducedMotion();
  return <div className="hero-core" onPointerMove={event => {
    if (reduced) return;
    const box = event.currentTarget.getBoundingClientRect();
    x.set((event.clientX - box.left - box.width / 2) * 0.055);
    y.set((event.clientY - box.top - box.height / 2) * 0.055);
  }} onPointerLeave={() => { x.set(0); y.set(0); }}>
    <div className="core-grid" />
    <motion.div className="core-image" style={{ x: fx, y: fy }}>
      <Image src="/nexus-core.webp" alt="Cyan orbital rings around the NEXUS AI core" width={1200} height={800} priority />
    </motion.div>
    <div className="core-coordinate core-top"><Cpu size={13} /> NEXUS CORE</div>
    <div className="core-coordinate core-right"><Activity size={13} /> AGENT NETWORK</div>
    <div className="core-coordinate core-bottom"><Box size={13} /> WORKFLOW ENGINE</div>
    <div className="core-axis" />
  </div>;
}
