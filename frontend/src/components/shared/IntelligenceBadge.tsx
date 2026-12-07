import { Badge } from "@/components/ui/badge";
import type { IntelligenceLevel } from "@/types/api";

const levelLabel: Record<IntelligenceLevel, string> = {
  village: "Village Intelligence",
  regional: "Regional Intelligence",
  investment: "Investment Intelligence",
  foundation: "Core Foundation",
};

const levelVariant: Record<IntelligenceLevel, "info" | "default" | "success" | "secondary"> = {
  village: "info",
  regional: "default",
  investment: "success",
  foundation: "secondary",
};

export function IntelligenceBadge({ level }: { level: IntelligenceLevel }) {
  return <Badge variant={levelVariant[level]}>{levelLabel[level]}</Badge>;
}
