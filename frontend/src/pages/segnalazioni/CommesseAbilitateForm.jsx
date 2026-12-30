import React, { useState } from "react";
import axios from "axios";
import { Button } from "../../components/ui/button";
import { Checkbox } from "../../components/ui/checkbox";
import { useToast } from "../../hooks/use-toast";
import { API, errMsg } from "./shared";

export const CommesseAbilitateForm = ({ tutte, abilitate, onSaved }) => {
  const [scelte, setScelte] = useState(abilitate);
  const [saving, setSaving] = useState(false);
  const { toast } = useToast();
  const allOn = scelte.length === tutte.length;

  const toggle = (id, on) => setScelte(on ? [...scelte, id] : scelte.filter((x) => x !== id));

  const save = async () => {
    setSaving(true);
    try {
      await axios.put(`${API}/segnalazioni/commesse-abilitate`, { commesse_ids: scelte });
      toast({ title: "Commesse dei Segnalatori salvate" });
      onSaved();
    } catch (e) {
      toast({ title: "Errore", description: errMsg(e, "Impossibile salvare le commesse"), variant: "destructive" });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-3" data-testid="commesse-abilitate-form">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm text-slate-500">Scegli quali commesse compaiono nei Segnalatori.</p>
        <Button type="button" size="sm" variant="ghost" onClick={() => setScelte(allOn ? [] : tutte.map((c) => c.id))} data-testid="commesse-abilitate-toggle-all">
          {allOn ? "Deseleziona tutte" : "Seleziona tutte"}
        </Button>
      </div>
      <div className="border rounded-lg divide-y max-h-[45vh] overflow-y-auto">
        {tutte.map((c) => (
          <label key={c.id} className="flex items-center gap-3 px-3 py-2.5 text-sm cursor-pointer hover:bg-slate-50">
            <Checkbox checked={scelte.includes(c.id)} onCheckedChange={(v) => toggle(c.id, !!v)} data-testid={`commessa-abilitata-${c.id}`} />
            {c.nome}
          </label>
        ))}
      </div>
      <Button onClick={save} disabled={saving} data-testid="commesse-abilitate-save-btn">
        {saving ? "Salvataggio..." : `Salva commesse (${scelte.length})`}
      </Button>
    </div>
  );
};
