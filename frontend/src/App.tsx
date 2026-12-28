import { useState } from 'react';
import { CompilerParetoLab } from './features/compiler/CompilerParetoLab';
import { GovernedRuntimePlane } from './features/runtime/GovernedRuntimePlane';
import { ControlTowerLayout } from './layouts/ControlTowerLayout';
import type { WorkspaceAct } from './types/ui';

export function App() {
  const [activeAct, setActiveAct] = useState<WorkspaceAct>('act1');

  return (
    <ControlTowerLayout activeAct={activeAct} onSelectAct={setActiveAct}>
      {activeAct === 'act1' ? <CompilerParetoLab /> : <GovernedRuntimePlane />}
    </ControlTowerLayout>
  );
}

export default App;
