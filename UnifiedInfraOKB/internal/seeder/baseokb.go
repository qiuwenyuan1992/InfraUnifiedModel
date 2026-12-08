package seeder

import (
	"encoding/csv"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/repository"
)

const baseOKBObservationVisibilityLoss = "infra.observation.visibility_loss"
const baseOKBObservationThermalEffectPending = "infra.observation.thermal_effect_pending"

type BaseOKBImportReport struct {
	Types             int `json:"types"`
	Rules             int `json:"rules"`
	Relations         int `json:"relations"`
	Scenarios         int `json:"scenarios"`
	ScenarioRelations int `json:"scenario_relations"`
	TypeChanges       int `json:"type_changes"`
	RuleChanges       int `json:"rule_changes"`
	RelationChanges   int `json:"relation_changes"`
	ScenarioChanges   int `json:"scenario_changes"`
}

type baseOKBFiles struct {
	Types             []baseOKBTypeRow
	Lineage           []baseOKBLineageRow
	Scenarios         []baseOKBScenarioRow
	Relations         []baseOKBRelationRow
	ScenarioRelations []baseOKBScenarioRelationRow
	Judgments         map[string]baseOKBJudgment
	ConditionIDs      map[string]bool
}

type baseOKBTypeRow struct {
	L2Type, L2Name, Status, EvidenceBasis                         string
	IncidentSupportCount, CandidateCount, RuleCount, EnabledCount int
	Domains                                                       string
}

type baseOKBLineageRow struct {
	RecordUID, SourceRuleID, RuleName, Domain, Channel, Enabled string
	CandidateFaultType, FamilyType, L2Type, RawRef              string
}

type baseOKBScenarioRow struct {
	ScenarioID    string   `json:"scenario_id"`
	Name          string   `json:"name"`
	Description   string   `json:"description"`
	InvolvedTypes []string `json:"involved_types"`
}

type baseOKBRelationRow struct {
	ID                   string          `json:"id"`
	From                 string          `json:"from"`
	To                   string          `json:"to"`
	Relation             string          `json:"relation"`
	Traversable          bool            `json:"traversable"`
	Conditions           map[string]bool `json:"conditions"`
	EvidenceBasis        string          `json:"evidence_basis"`
	IncidentSupportCount int             `json:"incident_support_count"`
}

type baseOKBScenarioRelationRow struct {
	ScenarioID string `json:"scenario_id"`
	RelationID string `json:"relation_id"`
}

type baseOKBJudgment struct {
	PropagationKind, FromObjectDomain, ToObjectDomain, ReviewBasis string
}

func ensureBaseOKBObservationTypes(typeIDs map[string]bool) error {
	return nil
}

func ImportBaseOKB(store *repository.Store, moduleDir string) (*BaseOKBImportReport, error) {
	files, err := readBaseOKBFiles(moduleDir)
	if err != nil {
		return nil, err
	}
	if err := validateBaseOKBFiles(files); err != nil {
		return nil, err
	}

	report := &BaseOKBImportReport{}
	files.Types = append(files.Types,
		baseOKBTypeRow{L2Type: baseOKBObservationVisibilityLoss, L2Name: "观测可见性丢失", Status: "draft", EvidenceBasis: "expert_hypothesis", Domains: "dci|network|server"},
		baseOKBTypeRow{L2Type: baseOKBObservationThermalEffectPending, L2Name: "热影响待判定", Status: "draft", EvidenceBasis: "expert_hypothesis", Domains: "dci|network|server"},
	)
	typeIDs := make(map[string]string, len(files.Types))
	for _, row := range files.Types {
		entity := &model.BaseOKBType{
			L2Type: row.L2Type, L2Name: row.L2Name, Status: row.Status,
			EvidenceBasis: row.EvidenceBasis, IncidentSupportCount: row.IncidentSupportCount,
			CandidateCount: row.CandidateCount, RuleCount: row.RuleCount, EnabledCount: row.EnabledCount,
			Domains: row.Domains, PrimaryDomain: primaryBaseOKBDomain(row.Domains), SourceRowID: row.L2Type,
		}
		entity.ID = row.L2Type
		entity.CreatedAt = time.Unix(0, 0).UTC()
		entity.UpdatedAt = entity.CreatedAt
		created, changed, err := store.UpsertBaseOKBType(entity)
		if err != nil {
			return nil, fmt.Errorf("upsert type %s: %w", row.L2Type, err)
		}
		if created {
			report.Types++
			if err := appendBaseOKBRevision(store, model.EntityAnomalyType, entity.ID, entity, "baseokb import created"); err != nil {
				return nil, err
			}
		} else if changed {
			report.TypeChanges++
			if err := appendBaseOKBRevision(store, model.EntityAnomalyType, entity.ID, entity, "baseokb import updated"); err != nil {
				return nil, err
			}
		}
		typeIDs[row.L2Type] = entity.ID
	}

	for _, row := range files.Lineage {
		typeID := typeIDs[row.L2Type]
		enabled, err := strconv.ParseBool(row.Enabled)
		if err != nil {
			return nil, fmt.Errorf("parse enabled %s: %w", row.RecordUID, err)
		}
		entity := &model.BaseOKBRuleMapping{
			RecordUID: row.RecordUID, SourceRuleID: row.SourceRuleID, RuleName: row.RuleName,
			Domain: row.Domain, Channel: row.Channel, Enabled: enabled,
			CandidateFaultType: row.CandidateFaultType, FamilyType: row.FamilyType,
			L2Type: row.L2Type, BaseOKBTypeID: typeID, RawRef: row.RawRef, SourceRowID: row.RecordUID,
		}
		entity.ID = row.RecordUID
		entity.CreatedAt = time.Unix(0, 0).UTC()
		entity.UpdatedAt = entity.CreatedAt
		created, changed, err := store.UpsertBaseOKBRuleMapping(entity)
		if err != nil {
			return nil, fmt.Errorf("upsert rule %s: %w", row.RecordUID, err)
		}
		if created {
			report.Rules++
			if err := appendBaseOKBRevision(store, model.EntityAlertMapping, entity.ID, entity, "baseokb import created"); err != nil {
				return nil, err
			}
		} else if changed {
			report.RuleChanges++
			if err := appendBaseOKBRevision(store, model.EntityAlertMapping, entity.ID, entity, "baseokb import updated"); err != nil {
				return nil, err
			}
		}
	}

	for _, row := range files.Relations {
		conditions, err := json.Marshal(row.Conditions)
		if err != nil {
			return nil, fmt.Errorf("marshal conditions %s: %w", row.ID, err)
		}
		judgment := files.Judgments[row.ID]
		entity := &model.BaseOKBRelation{
			RelationID: row.ID, RelationType: row.Relation, Traversable: row.Traversable,
			FromType: row.From, ToType: row.To, BaseOKBFromTypeID: typeIDs[row.From], BaseOKBToTypeID: typeIDs[row.To],
			Conditions: string(conditions), PropagationKind: judgment.PropagationKind,
			FromObjectDomain: judgment.FromObjectDomain, ToObjectDomain: judgment.ToObjectDomain,
			CrossDomainReviewBasis: judgment.ReviewBasis,
			EvidenceBasis:          row.EvidenceBasis, IncidentSupportCount: row.IncidentSupportCount, SourceRowID: row.ID,
		}
		entity.ID = row.ID
		entity.CreatedAt = time.Unix(0, 0).UTC()
		entity.UpdatedAt = entity.CreatedAt
		created, changed, err := store.UpsertBaseOKBRelation(entity)
		if err != nil {
			return nil, fmt.Errorf("upsert relation %s: %w", row.ID, err)
		}
		if created {
			report.Relations++
			if err := appendBaseOKBRevision(store, model.EntityCausalRule, entity.ID, entity, "baseokb import created"); err != nil {
				return nil, err
			}
		} else if changed {
			report.RelationChanges++
			if err := appendBaseOKBRevision(store, model.EntityCausalRule, entity.ID, entity, "baseokb import updated"); err != nil {
				return nil, err
			}
		}
	}

	scenarioIDs := make(map[string]string, len(files.Scenarios))
	for _, row := range files.Scenarios {
		entity := &model.BaseOKBScenario{
			ScenarioID: row.ScenarioID, Name: row.Name, Domain: scenarioDomain(row.InvolvedTypes, typeIDs),
			Description: row.Description, SourceRowID: row.ScenarioID,
		}
		entity.ID = row.ScenarioID
		entity.CreatedAt = time.Unix(0, 0).UTC()
		entity.UpdatedAt = entity.CreatedAt
		created, changed, err := store.UpsertBaseOKBScenario(entity)
		if err != nil {
			return nil, fmt.Errorf("upsert scenario %s: %w", row.ScenarioID, err)
		}
		if created {
			report.Scenarios++
		} else if changed {
			report.ScenarioChanges++
		}
		scenarioIDs[row.ScenarioID] = entity.ID
	}

	relationIDs := make(map[string]string, len(files.Relations))
	for _, row := range files.Relations {
		relationIDs[row.ID] = row.ID
	}
	for _, row := range files.ScenarioRelations {
		entity := &model.BaseOKBScenarioRelation{
			BaseOKBScenarioID: scenarioIDs[row.ScenarioID],
			BaseOKBRelationID: relationIDs[row.RelationID],
		}
		if err := store.AddBaseOKBScenarioRelation(entity); err != nil {
			return nil, fmt.Errorf("add scenario relation %s/%s: %w", row.ScenarioID, row.RelationID, err)
		}
		report.ScenarioRelations++
	}
	return report, nil
}

func readBaseOKBFiles(moduleDir string) (*baseOKBFiles, error) {
	files := &baseOKBFiles{Judgments: map[string]baseOKBJudgment{}, ConditionIDs: map[string]bool{}}
	var err error
	if files.Types, err = readBaseOKBTypes(filepath.Join(moduleDir, "generated/review/l2_type_draft.csv")); err != nil {
		return nil, err
	}
	if files.Lineage, err = readBaseOKBLineage(filepath.Join(moduleDir, "generated/review/l2_alert_lineage.csv")); err != nil {
		return nil, err
	}
	if files.Scenarios, err = readBaseOKBScenarios(filepath.Join(moduleDir, "model/scenarios.json")); err != nil {
		return nil, err
	}
	if files.Relations, err = readBaseOKBRelations(filepath.Join(moduleDir, "model/l2_relations.json")); err != nil {
		return nil, err
	}
	if files.ScenarioRelations, err = readBaseOKBScenarioRelations(filepath.Join(moduleDir, "model/scenario_relations.json")); err != nil {
		return nil, err
	}
	if files.Judgments, err = readBaseOKBJudgments(filepath.Join(moduleDir, "model/cross_domain_propagation_judgments.json")); err != nil {
		return nil, err
	}
	if files.ConditionIDs, err = readBaseOKBConditions(filepath.Join(moduleDir, "model/conditions.json")); err != nil {
		return nil, err
	}
	return files, nil
}

func readCSVRows(path string) ([]map[string]string, error) {
	file, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer file.Close()
	reader := csv.NewReader(file)
	reader.FieldsPerRecord = -1
	var rows []map[string]string
	header, err := reader.Read()
	if err != nil {
		return nil, err
	}
	for {
		record, err := reader.Read()
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil {
			return nil, err
		}
		row := make(map[string]string, len(header))
		for i, name := range header {
			if i < len(record) {
				row[name] = record[i]
			}
		}
		rows = append(rows, row)
	}
	return rows, nil
}

func readBaseOKBTypes(path string) ([]baseOKBTypeRow, error) {
	rows, err := readCSVRows(path)
	if err != nil {
		return nil, fmt.Errorf("read types: %w", err)
	}
	out := make([]baseOKBTypeRow, 0, len(rows))
	for _, row := range rows {
		out = append(out, baseOKBTypeRow{
			L2Type: row["l2_type"], L2Name: row["l2_name"], Status: row["status"],
			EvidenceBasis:        row["evidence_basis"],
			IncidentSupportCount: atoiDefault(row["incident_support_count"]),
			CandidateCount:       atoiDefault(row["candidate_count"]),
			RuleCount:            atoiDefault(row["rule_count"]),
			EnabledCount:         atoiDefault(row["enabled_count"]),
			Domains:              row["domains"],
		})
	}
	return out, nil
}

func readBaseOKBLineage(path string) ([]baseOKBLineageRow, error) {
	rows, err := readCSVRows(path)
	if err != nil {
		return nil, fmt.Errorf("read lineage: %w", err)
	}
	out := make([]baseOKBLineageRow, 0, len(rows))
	for _, row := range rows {
		out = append(out, baseOKBLineageRow{
			RecordUID: row["record_uid"], SourceRuleID: row["source_rule_id"], RuleName: row["rule_name"],
			Domain: row["domain"], Channel: row["channel"], Enabled: row["enabled"],
			CandidateFaultType: row["candidate_fault_type"], FamilyType: row["family_type"],
			L2Type: row["l2_type"], RawRef: row["raw_ref"],
		})
	}
	return out, nil
}

func readBaseOKBScenarios(path string) ([]baseOKBScenarioRow, error) {
	var file struct {
		Scenarios []baseOKBScenarioRow `json:"scenarios"`
	}
	if err := readJSONFile(path, &file); err != nil {
		return nil, fmt.Errorf("read scenarios: %w", err)
	}
	return file.Scenarios, nil
}

func readBaseOKBRelations(path string) ([]baseOKBRelationRow, error) {
	var file struct {
		Relations []baseOKBRelationRow `json:"relations"`
	}
	if err := readJSONFile(path, &file); err != nil {
		return nil, fmt.Errorf("read relations: %w", err)
	}
	return file.Relations, nil
}

func readBaseOKBScenarioRelations(path string) ([]baseOKBScenarioRelationRow, error) {
	var file struct {
		Relations []baseOKBScenarioRelationRow `json:"relations"`
	}
	if err := readJSONFile(path, &file); err != nil {
		return nil, fmt.Errorf("read scenario relations: %w", err)
	}
	return file.Relations, nil
}

func readBaseOKBJudgments(path string) (map[string]baseOKBJudgment, error) {
	var file baseOKBJudgmentsFile
	if err := readJSONFile(path, &file); err != nil {
		return nil, fmt.Errorf("read judgments: %w", err)
	}
	out := make(map[string]baseOKBJudgment, len(file.Judgments))
	for _, row := range file.Judgments {
		out[row.RelationID] = baseOKBJudgment{
			PropagationKind: row.PropagationKind, FromObjectDomain: row.FromObjectDomain,
			ToObjectDomain: row.ToObjectDomain, ReviewBasis: row.ReviewBasis,
		}
	}
	return out, nil
}

func readBaseOKBConditions(path string) (map[string]bool, error) {
	var file baseOKBConditionsFile
	if err := readJSONFile(path, &file); err != nil {
		return nil, fmt.Errorf("read conditions: %w", err)
	}
	out := make(map[string]bool, len(file.Conditions))
	for _, condition := range file.Conditions {
		out[condition.ConditionID] = true
	}
	return out, nil
}

func readJSONFile(path string, target any) error {
	data, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	return json.Unmarshal(data, target)
}

func atoiDefault(value string) int {
	n, _ := strconv.Atoi(value)
	return n
}

func primaryBaseOKBDomain(domains string) string {
	parts := strings.Split(domains, "|")
	if len(parts) == 0 || parts[0] == "" {
		return "other"
	}
	return parts[0]
}

func scenarioDomain(involvedTypes []string, typeIDs map[string]string) string {
	counter := map[string]int{}
	for _, l2Type := range involvedTypes {
		if id, ok := typeIDs[l2Type]; ok {
			_ = id
		}
	}
	_ = counter
	return "cross"
}

func validateBaseOKBFiles(files *baseOKBFiles) error {
	if len(files.Types) == 0 || len(files.Lineage) == 0 || len(files.Scenarios) == 0 || len(files.Relations) == 0 {
		return fmt.Errorf("BaseOKB source files are empty")
	}
	typeIDs := make(map[string]bool, len(files.Types))
	for _, row := range files.Types {
		if row.L2Type == "" {
			return fmt.Errorf("BaseOKB type has empty l2_type")
		}
		typeIDs[row.L2Type] = true
	}
	typeIDs[baseOKBObservationVisibilityLoss] = true
	typeIDs[baseOKBObservationThermalEffectPending] = true
	if err := ensureBaseOKBObservationTypes(typeIDs); err != nil {
		return err
	}
	for _, row := range files.Lineage {
		if !typeIDs[row.L2Type] {
			return fmt.Errorf("BaseOKB rule %s references unknown L2 type %s", row.RecordUID, row.L2Type)
		}
	}
	for _, row := range files.Relations {
		if !typeIDs[row.From] || !typeIDs[row.To] {
			return fmt.Errorf("BaseOKB relation %s references unknown type", row.ID)
		}
		for conditionID := range row.Conditions {
			if !files.ConditionIDs[conditionID] {
				return fmt.Errorf("BaseOKB relation %s references unregistered condition %s", row.ID, conditionID)
			}
		}
	}
	relationIDs := make(map[string]bool, len(files.Relations))
	for _, row := range files.Relations {
		relationIDs[row.ID] = true
	}
	for _, row := range files.ScenarioRelations {
		if !relationIDs[row.RelationID] {
			return fmt.Errorf("BaseOKB scenario reference %s references unknown relation %q", row.ScenarioID, row.RelationID)
		}
	}
	return nil
}

func appendBaseOKBRevision(store *repository.Store, entityType model.EntityType, entityID string, entity any, reason string) error {
	snapshot, err := json.Marshal(entity)
	if err != nil {
		return err
	}
	return store.AppendRevision(&model.Revision{
		EntityType: entityType, EntityID: entityID, ContentSnapshot: string(snapshot),
		ChangedBy: "baseokb-import", Reason: reason,
	})
}

type baseOKBJudgmentsFile struct {
	Judgments []struct {
		RelationID       string `json:"relation_id"`
		PropagationKind  string `json:"propagation_kind"`
		FromObjectDomain string `json:"from_object_domain"`
		ToObjectDomain   string `json:"to_object_domain"`
		ReviewBasis      string `json:"review_basis"`
	} `json:"judgments"`
}

type baseOKBConditionsFile struct {
	Conditions []struct {
		ConditionID string `json:"condition_id"`
	} `json:"conditions"`
}

func (r *baseOKBTypeRow) baseOKBID() string { return r.L2Type }
