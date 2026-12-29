import React from "react";
import { motion } from "framer-motion";

/** How a billed amount divides into covered and at-risk money. Decorative: the figures sit beside it. */
export const SplitBar: React.FC<{ covered: number; total: number; className?: string }> = ({
  covered,
  total,
  className = "h-2",
}) => {
  const pct = total > 0 ? Math.min(100, Math.max(0, (covered / total) * 100)) : 0;

  return (
    <div aria-hidden="true" className={`overflow-hidden rounded-full ${className}`}>
      <motion.div
        initial={{ x: "-100%" }}
        animate={{ x: 0 }}
        transition={{ duration: 0.9, ease: [0.22, 1, 0.36, 1] }}
        className="flex h-full gap-0.5"
      >
        {pct > 0 && <span style={{ flexGrow: pct }} className="basis-0 bg-emerald-500" />}
        {pct < 100 && <span style={{ flexGrow: 100 - pct }} className="basis-0 bg-rose-500" />}
      </motion.div>
    </div>
  );
};
