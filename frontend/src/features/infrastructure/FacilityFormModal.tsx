import { AlertCircle, PlusCircle, X } from "lucide-react";
import * as React from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { toast } from "@/hooks/useToast";
import { ApiClientError } from "@/services/apiClient";
import { infraService } from "@/services/infraService";
import type {
  EpistemicClassification,
  GeoEntitySummary,
  InfrastructureCategoryItem,
  OperationalStatus,
  OwnershipType,
  PhysicalCondition,
  SourceType,
} from "@/types/api";

export interface FacilityFormModalProps {
  open: boolean;
  categories: InfrastructureCategoryItem[];
  geoEntities: GeoEntitySummary[];
  onClose: () => void;
  onCreated: () => void;
}

export function FacilityFormModal({
  open,
  categories,
  geoEntities,
  onClose,
  onCreated,
}: FacilityFormModalProps) {
  const [facilityName, setFacilityName] = React.useState("");
  const [categoryId, setCategoryId] = React.useState(categories[0]?.id ?? "");
  const [facilityTypeId, setFacilityTypeId] = React.useState(
    categories[0]?.facility_types[0]?.id ?? ""
  );
  const [geoEntityId, setGeoEntityId] = React.useState(geoEntities[0]?.id ?? "");
  const [ownershipType, setOwnershipType] = React.useState<OwnershipType>("government");
  const [managingAuthority, setManagingAuthority] = React.useState("");
  const [externalId, setExternalId] = React.useState("");
  const [latitude, setLatitude] = React.useState("");
  const [longitude, setLongitude] = React.useState("");
  const [operationalStatus, setOperationalStatus] = React.useState<OperationalStatus>("unknown");
  const [physicalCondition, setPhysicalCondition] = React.useState<PhysicalCondition>("not_assessed");
  const [sourceType, setSourceType] = React.useState<SourceType>("field_survey");
  const [sourceName, setSourceName] = React.useState("Field Survey Submission");
  const [epistemic, setEpistemic] = React.useState<EpistemicClassification>("field_surveyed");
  const [isSynthetic, setIsSynthetic] = React.useState(false);

  // Conditional category-specific attributes & capacity metrics
  const [attributesState, setAttributesState] = React.useState<Record<string, unknown>>({});
  const [capacityValues, setCapacityValues] = React.useState<Record<string, string>>({});
  const [householdsServed, setHouseholdsServed] = React.useState("");
  const [populationServed, setPopulationServed] = React.useState("");

  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (!categoryId && categories.length > 0) {
      setCategoryId(categories[0].id);
      setFacilityTypeId(categories[0].facility_types[0]?.id ?? "");
    }
  }, [categories, categoryId]);

  React.useEffect(() => {
    if (!geoEntityId && geoEntities.length > 0) {
      setGeoEntityId(geoEntities[0].id);
    }
  }, [geoEntities, geoEntityId]);

  if (!open) return null;

  const selectedCategory = categories.find((c) => c.id === categoryId) ?? categories[0];
  const typesForCat = selectedCategory?.facility_types ?? [];
  const selectedFacilityType =
    typesForCat.find((t) => t.id === facilityTypeId) ?? typesForCat[0];
  type AttrPropSchema = { type?: string; enum?: string[]; maxLength?: number };
  const extraProps = (
    selectedFacilityType?.extra_attribute_schema as
      | { properties?: Record<string, AttrPropSchema> }
      | null
      | undefined
  )?.properties;
  const attrProps: Record<string, AttrPropSchema> = {
    ...(selectedCategory?.attribute_schema?.properties ?? {}),
    ...(extraProps ?? {}),
  };
  const capacityDefs = selectedCategory?.capacity_metrics_schema ?? [];

  const handleCategoryChange = (nextCatId: string) => {
    setCategoryId(nextCatId);
    const cat = categories.find((c) => c.id === nextCatId);
    setFacilityTypeId(cat?.facility_types[0]?.id ?? "");
    // Reset category-specific conditional values so irrelevant fields never leak across domains
    setAttributesState({});
    setCapacityValues({});
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!facilityName.trim() || !geoEntityId || !categoryId || !facilityTypeId) {
      setErrorMsg("Facility name, category, type, and geographic unit are required.");
      return;
    }

    const parsedLat = latitude.trim() ? Number(latitude) : null;
    const parsedLng = longitude.trim() ? Number(longitude) : null;
    if ((parsedLat === null) !== (parsedLng === null)) {
      setErrorMsg("Provide both latitude and longitude or leave both empty.");
      return;
    }

    const metricsPayload = capacityDefs
      .map((def) => {
        const raw = capacityValues[def.key]?.trim();
        if (!raw) return null;
        if (def.value_type === "integer" || def.value_type === "number") {
          return {
            metric_key: def.key,
            metric_label: def.label,
            numeric_value: Number(raw),
            unit: def.unit ?? undefined,
          };
        }
        return {
          metric_key: def.key,
          metric_label: def.label,
          text_value: raw,
          unit: def.unit ?? undefined,
        };
      })
      .filter((x): x is NonNullable<typeof x> => x !== null);

    setSubmitting(true);
    setErrorMsg(null);
    try {
      await infraService.createFacility({
        facility_name: facilityName.trim(),
        geographic_entity_id: geoEntityId,
        category_id: categoryId,
        facility_type_id: facilityTypeId,
        latitude: parsedLat,
        longitude: parsedLng,
        ownership_type: ownershipType,
        managing_authority: managingAuthority.trim() || null,
        external_identifier: externalId.trim() || null,
        operational_status: operationalStatus,
        physical_condition: physicalCondition,
        attributes: Object.fromEntries(
          Object.entries(attributesState).filter(([k]) => k in attrProps)
        ),
        capacity_metrics: metricsPayload,
        service_coverage:
          householdsServed.trim() || populationServed.trim()
            ? {
                households_served: householdsServed.trim() ? Number(householdsServed) : null,
                population_served: populationServed.trim() ? Number(populationServed) : null,
                coverage_basis: "reported",
                source_name: sourceName.trim() || "Manual Entry",
              }
            : null,
        provenance: {
          source_type: sourceType,
          source_name: sourceName.trim() || "Manual Entry",
          epistemic_classification: epistemic,
        },
        is_synthetic: isSynthetic,
      });
      toast({
        title: "Facility created",
        description: `${facilityName.trim()} recorded with provenance (${epistemic}).`,
        variant: "success",
      });
      onCreated();
      onClose();
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Failed to create facility.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Create Infrastructure Facility"
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm"
    >
      <Card className="max-h-[90vh] w-full max-w-2xl overflow-y-auto">
        <CardHeader className="flex flex-row items-start justify-between gap-4 border-b border-border pb-4">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <PlusCircle className="h-4 w-4 text-primary" />
              Register Infrastructure / Public-Service Facility
            </CardTitle>
            <CardDescription className="mt-1 text-xs">
              Captures separated existence, operational status, physical condition, category-specific
              capacity, and source provenance.
            </CardDescription>
          </div>
          <Button type="button" variant="ghost" size="icon" onClick={onClose} aria-label="Close">
            <X className="h-4 w-4" />
          </Button>
        </CardHeader>

        <CardContent className="pt-4">
          <form onSubmit={handleSubmit} className="space-y-4 text-xs">
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="fac-name" className="block font-medium">
                  Facility Name *
                </label>
                <Input
                  id="fac-name"
                  value={facilityName}
                  onChange={(e) => setFacilityName(e.target.value)}
                  placeholder="e.g. Govt Primary School..."
                  className="mt-1"
                />
              </div>
              <div>
                <label htmlFor="fac-geo" className="block font-medium">
                  Geographic Entity *
                </label>
                <select
                  id="fac-geo"
                  value={geoEntityId}
                  onChange={(e) => setGeoEntityId(e.target.value)}
                  className="mt-1 h-9 w-full rounded-md border border-input bg-card px-2.5 text-xs"
                >
                  {geoEntities.length === 0 ? (
                    <option value="">No geographic entities imported yet</option>
                  ) : null}
                  {geoEntities.map((g) => (
                    <option key={g.id} value={g.id}>
                      {g.official_name} ({g.admin_level}
                      {g.lgd_code ? ` · LGD ${g.lgd_code}` : ""})
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="fac-cat" className="block font-medium">
                  Infrastructure Category *
                </label>
                <select
                  id="fac-cat"
                  value={categoryId}
                  onChange={(e) => handleCategoryChange(e.target.value)}
                  className="mt-1 h-9 w-full rounded-md border border-input bg-card px-2.5 text-xs"
                >
                  {categories.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="fac-type" className="block font-medium">
                  Facility Type *
                </label>
                <select
                  id="fac-type"
                  value={facilityTypeId}
                  onChange={(e) => setFacilityTypeId(e.target.value)}
                  className="mt-1 h-9 w-full rounded-md border border-input bg-card px-2.5 text-xs"
                >
                  {typesForCat.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-4">
              <div>
                <label htmlFor="fac-op" className="block font-medium">
                  Operational Status
                </label>
                <select
                  id="fac-op"
                  value={operationalStatus}
                  onChange={(e) => setOperationalStatus(e.target.value as OperationalStatus)}
                  className="mt-1 h-9 w-full rounded-md border border-input bg-card px-2 text-xs"
                >
                  <option value="unknown">Unknown</option>
                  <option value="operational">Operational</option>
                  <option value="partially_operational">Partially Operational</option>
                  <option value="temporarily_non_operational">Temporarily Non-Operational</option>
                  <option value="permanently_closed">Permanently Closed</option>
                  <option value="under_construction">Under Construction</option>
                </select>
              </div>
              <div>
                <label htmlFor="fac-cond" className="block font-medium">
                  Physical Condition
                </label>
                <select
                  id="fac-cond"
                  value={physicalCondition}
                  onChange={(e) => setPhysicalCondition(e.target.value as PhysicalCondition)}
                  className="mt-1 h-9 w-full rounded-md border border-input bg-card px-2 text-xs"
                >
                  <option value="not_assessed">Not Assessed</option>
                  <option value="good">Good</option>
                  <option value="fair">Fair</option>
                  <option value="poor">Poor</option>
                  <option value="critical">Critical</option>
                </select>
              </div>
              <div>
                <label htmlFor="fac-own" className="block font-medium">
                  Ownership
                </label>
                <select
                  id="fac-own"
                  value={ownershipType}
                  onChange={(e) => setOwnershipType(e.target.value as OwnershipType)}
                  className="mt-1 h-9 w-full rounded-md border border-input bg-card px-2 text-xs"
                >
                  <option value="government">Government</option>
                  <option value="community">Community</option>
                  <option value="private">Private</option>
                  <option value="ppp">PPP</option>
                  <option value="ngo">NGO</option>
                  <option value="unknown">Unknown</option>
                </select>
              </div>
              <div>
                <label htmlFor="fac-ext" className="block font-medium">
                  External ID
                </label>
                <Input
                  id="fac-ext"
                  value={externalId}
                  onChange={(e) => setExternalId(e.target.value)}
                  placeholder="UDISE / HFR / Code"
                  className="mt-1"
                />
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-3">
              <div>
                <label htmlFor="fac-lat" className="block font-medium">
                  Latitude (WGS84)
                </label>
                <Input
                  id="fac-lat"
                  value={latitude}
                  onChange={(e) => setLatitude(e.target.value)}
                  placeholder="20.0300"
                  className="mt-1"
                />
              </div>
              <div>
                <label htmlFor="fac-lng" className="block font-medium">
                  Longitude (WGS84)
                </label>
                <Input
                  id="fac-lng"
                  value={longitude}
                  onChange={(e) => setLongitude(e.target.value)}
                  placeholder="78.0300"
                  className="mt-1"
                />
              </div>
              <div>
                <label htmlFor="fac-auth" className="block font-medium">
                  Managing Authority
                </label>
                <Input
                  id="fac-auth"
                  value={managingAuthority}
                  onChange={(e) => setManagingAuthority(e.target.value)}
                  placeholder="e.g. Dept of Health"
                  className="mt-1"
                />
              </div>
            </div>

            {/* Category-Specific Conditional Attributes */}
            {Object.keys(attrProps).length > 0 ? (
              <div className="rounded-md border border-border bg-muted/25 p-3">
                <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                  {selectedCategory?.name} — Category Attributes
                </div>
                <div className="grid gap-2.5 sm:grid-cols-2">
                  {Object.entries(attrProps).map(([key, schema]) => {
                    if (schema.type === "boolean") {
                      return (
                        <label key={key} className="inline-flex items-center gap-2">
                          <input
                            type="checkbox"
                            checked={Boolean(attributesState[key])}
                            onChange={(ev) =>
                              setAttributesState((prev) => ({
                                ...prev,
                                [key]: ev.target.checked,
                              }))
                            }
                          />
                          <span className="capitalize">{key.replace(/_/g, " ")}</span>
                        </label>
                      );
                    }
                    if (schema.enum) {
                      return (
                        <div key={key}>
                          <label className="block text-[11px] font-medium capitalize">
                            {key.replace(/_/g, " ")}
                          </label>
                          <select
                            value={String(attributesState[key] ?? "")}
                            onChange={(ev) => {
                              const v = ev.target.value;
                              setAttributesState((prev) => {
                                const next = { ...prev };
                                if (v) next[key] = v;
                                else delete next[key];
                                return next;
                              });
                            }}
                            className="mt-1 h-8 w-full rounded-md border border-input bg-card px-2 text-xs"
                          >
                            <option value="">Unspecified</option>
                            {schema.enum.map((opt) => (
                              <option key={opt} value={opt}>
                                {opt}
                              </option>
                            ))}
                          </select>
                        </div>
                      );
                    }
                    return (
                      <div key={key}>
                        <label className="block text-[11px] font-medium capitalize">
                          {key.replace(/_/g, " ")}
                        </label>
                        <Input
                          value={String(attributesState[key] ?? "")}
                          onChange={(ev) => {
                            const v = ev.target.value;
                            setAttributesState((prev) => {
                              const next = { ...prev };
                              if (v) next[key] = v;
                              else delete next[key];
                              return next;
                            });
                          }}
                          className="mt-1 h-8 text-xs"
                        />
                      </div>
                    );
                  })}
                </div>
              </div>
            ) : null}

            {/* Conditional Category-Specific Capacity Fields */}
            {capacityDefs.length > 0 ? (
              <div className="rounded-md border border-border bg-muted/25 p-3">
                <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Category Capacity Metrics (leave blank if unknown — never assumed 0)
                </div>
                <div className="grid gap-2.5 sm:grid-cols-2">
                  {capacityDefs.map((def) => (
                    <div key={def.key}>
                      <label htmlFor={`cap-${def.key}`} className="block text-[11px] font-medium">
                        {def.label} {def.unit ? `(${def.unit})` : ""}
                      </label>
                      <Input
                        id={`cap-${def.key}`}
                        type={def.value_type === "string" ? "text" : "number"}
                        min={def.min ?? undefined}
                        value={capacityValues[def.key] ?? ""}
                        onChange={(ev) =>
                          setCapacityValues((prev) => ({
                            ...prev,
                            [def.key]: ev.target.value,
                          }))
                        }
                        placeholder="Unknown"
                        className="mt-1 h-8 text-xs"
                      />
                    </div>
                  ))}
                </div>
              </div>
            ) : null}

            {/* Service Coverage & Provenance */}
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="fac-hh" className="block font-medium">
                  Households Served (optional)
                </label>
                <Input
                  id="fac-hh"
                  type="number"
                  min={0}
                  value={householdsServed}
                  onChange={(e) => setHouseholdsServed(e.target.value)}
                  className="mt-1"
                />
              </div>
              <div>
                <label htmlFor="fac-pop" className="block font-medium">
                  Population Served (optional)
                </label>
                <Input
                  id="fac-pop"
                  type="number"
                  min={0}
                  value={populationServed}
                  onChange={(e) => setPopulationServed(e.target.value)}
                  className="mt-1"
                />
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-3">
              <div>
                <label htmlFor="fac-src-type" className="block font-medium">
                  Source Type
                </label>
                <select
                  id="fac-src-type"
                  value={sourceType}
                  onChange={(e) => setSourceType(e.target.value as SourceType)}
                  className="mt-1 h-9 w-full rounded-md border border-input bg-card px-2 text-xs"
                >
                  <option value="field_survey">Field Survey</option>
                  <option value="official_registry">Official Registry</option>
                  <option value="government_dataset">Government Dataset</option>
                  <option value="government_report">Government Report</option>
                  <option value="authorized_submission">Authorized Submission</option>
                </select>
              </div>
              <div>
                <label htmlFor="fac-src-name" className="block font-medium">
                  Source Name *
                </label>
                <Input
                  id="fac-src-name"
                  value={sourceName}
                  onChange={(e) => setSourceName(e.target.value)}
                  className="mt-1"
                />
              </div>
              <div>
                <label htmlFor="fac-ep" className="block font-medium">
                  Data Classification
                </label>
                <select
                  id="fac-ep"
                  value={epistemic}
                  onChange={(e) => setEpistemic(e.target.value as EpistemicClassification)}
                  className="mt-1 h-9 w-full rounded-md border border-input bg-card px-2 text-xs"
                >
                  <option value="field_surveyed">Field Surveyed</option>
                  <option value="user_submitted">User Submitted (Unverified)</option>
                  <option value="official_unverified_recent">Official (Unverified Recent)</option>
                  <option value="estimated">Estimated</option>
                </select>
              </div>
            </div>

            <label className="inline-flex items-center gap-2">
              <input
                type="checkbox"
                checked={isSynthetic}
                onChange={(e) => setIsSynthetic(e.target.checked)}
              />
              <span>Mark as Synthetic Test / Demo Fixture (non-official)</span>
            </label>

            {errorMsg ? (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 p-2.5 text-xs text-red-900"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{errorMsg}</span>
              </div>
            ) : null}

            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" size="sm" onClick={onClose}>
                Cancel
              </Button>
              <Button type="submit" size="sm" disabled={submitting}>
                {submitting ? "Saving..." : "Save Facility"}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
