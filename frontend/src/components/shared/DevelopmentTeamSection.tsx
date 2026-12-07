import { Users } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

interface DeveloperMember {
  name: string;
  role: "Backend Developer" | "Frontend Developer";
  education: string;
  description: string;
  photo: string;
}

const GRAMLENS_DEVELOPERS: readonly DeveloperMember[] = [
  {
    name: "Ishan Kumar Yadav",
    role: "Backend Developer",
    education: "Third-year B.Tech, Computer Science and Engineering",
    description: "Designs and develops GramLens's backend architecture, APIs, database integrations and geospatial intelligence services, focusing on reliable data processing and scalable application functionality.",
    photo: "/developers/ishan-kumar-yadav.jpg",
  },
  {
    name: "Ayushi Kesarwani",
    role: "Frontend Developer",
    education: "Third-year B.Tech, Computer Science and Engineering",
    description: "Develops GramLens's user-facing experience, bringing its features to life through clean interfaces, intuitive navigation, responsive page designs and interactive data visualizations.",
    photo: "/developers/ayushi-kesarwani.jpg",
  },
];

export interface DevelopmentTeamSectionProps {
  compact?: boolean;
}

export function DevelopmentTeamSection({ compact = false }: DevelopmentTeamSectionProps) {
  return (
    <Card className={compact ? undefined : "border-border bg-card"}>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Users className="h-4 w-4 text-primary" />
            <CardTitle className={compact ? "text-base" : "text-lg"}>Development Team</CardTitle>
          </div>
          <Badge variant="secondary">Developers</Badge>
        </div>
        <CardDescription>
          Core platform engineering contributors for GramLens.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <div className="grid gap-4 sm:grid-cols-2">
          {GRAMLENS_DEVELOPERS.map((member) => (
            <div
              key={member.name}
              className="flex items-center justify-between gap-3 rounded-lg border border-border bg-background p-4"
            >
              <div className="flex items-start gap-4">
                <img
                  src={member.photo}
                  alt={member.name}
                  className="h-20 w-20 shrink-0 rounded-2xl object-cover ring-1 ring-border shadow-[0_10px_28px_hsl(var(--foreground)/0.12)]"
                />
                <div>
                  <div className="text-base font-semibold text-foreground">{member.name}</div>
                  <Badge variant="outline" className="mt-1.5">{member.role}</Badge>
                  <div className="mt-2 text-xs leading-relaxed text-foreground/80">{member.education}</div>
                  <p className="mt-2 max-w-sm text-xs leading-relaxed text-muted-foreground">{member.description}</p>
                </div>
              </div>
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}
