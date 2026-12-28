/**
 * Presentation-only UI placeholder types for Phase A Control Tower structural shells.
 * None of these types represent backend API wire schemas.
 */

import type { MASTCode, ModelTier, PolicyVerdict, ReversibilityTier, RunStatus } from './contracts';

export type WorkspaceAct = 'act1' | 'act2';

export type SemanticTone = 'neutral' | 'pass' | 'warn' | 'block';

export type SubsystemStateLabel = 'NOT CONNECTED' | 'PENDING BACKEND';

export interface TopStatusItem {
  key: 'compiler' | 'runtime' | 'governance' | 'api';
  label: string;
  value: SubsystemStateLabel;
  tone: SemanticTone;
  detail?: string;
}

export interface CascadeSlotDescriptor {
  tier: Exclude<ModelTier, 'deterministic'>;
  roleLabel: string;
  envVar: string;
  configuredModel: string;
  rpmTarget: number;
}

export interface ScenarioDescriptor {
  id: string;
  code: string;
  title: string;
  targetMechanism: string;
  expectedOutcome: string;
}

export interface MastModeDescriptor {
  code: MASTCode;
  scope: string;
}

export interface GovernanceTaxonomySummary {
  reversibilityTiers: ReversibilityTier[];
  policyVerdicts: PolicyVerdict[];
  runStatuses: RunStatus[];
}
