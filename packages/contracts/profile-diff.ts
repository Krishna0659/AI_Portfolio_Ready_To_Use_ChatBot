import type {Fact,Profile} from './profile';

export type ProfileDiff = {
  addedFacts: Array<{ sectionTitle: string; fact: Fact }>;
  modifiedFacts: Array<{ sectionTitle: string; before: string; after: string }>;
  removedFacts: Array<{ sectionTitle: string; fact: Fact }>;
  displayNameChanged: boolean;
  headlineChanged: boolean;
  totalChanges: number;
};

export function profileDiff(base: Profile, current: Profile): ProfileDiff {
  const baseFactMap = new Map<string, { sectionTitle: string; fact: Fact }>();
  for (const s of base.sections) {
    for (const f of s.facts) {
      baseFactMap.set(f.id, { sectionTitle: s.title, fact: f });
    }
  }

  const currentFactMap = new Map<string, { sectionTitle: string; fact: Fact }>();
  for (const s of current.sections) {
    for (const f of s.facts) {
      currentFactMap.set(f.id, { sectionTitle: s.title, fact: f });
    }
  }

  const addedFacts: ProfileDiff['addedFacts'] = [];
  const modifiedFacts: ProfileDiff['modifiedFacts'] = [];
  const removedFacts: ProfileDiff['removedFacts'] = [];

  for (const s of current.sections) {
    for (const f of s.facts) {
      const prior = baseFactMap.get(f.id);
      if (!prior) {
        addedFacts.push({ sectionTitle: s.title, fact: f });
      } else if (prior.fact.text !== f.text) {
        modifiedFacts.push({ sectionTitle: s.title, before: prior.fact.text, after: f.text });
      }
    }
  }

  for (const s of base.sections) {
    for (const f of s.facts) {
      if (!currentFactMap.has(f.id)) {
        removedFacts.push({ sectionTitle: s.title, fact: f });
      }
    }
  }

  const displayNameChanged = base.displayName !== current.displayName;
  const headlineChanged = base.headline !== current.headline;
  const totalChanges = addedFacts.length + modifiedFacts.length + removedFacts.length + (displayNameChanged ? 1 : 0) + (headlineChanged ? 1 : 0);

  return { addedFacts, modifiedFacts, removedFacts, displayNameChanged, headlineChanged, totalChanges };
}
