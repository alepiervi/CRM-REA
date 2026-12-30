import React, { useState } from "react";
import axios from "axios";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";
import { Label } from "../../components/ui/label";
import { Switch } from "../../components/ui/switch";
import { useToast } from "../../hooks/use-toast";
import { API, errMsg } from "./shared";

const COLORI = ["#1d4ed8", "#0f766e", "#15803d", "#a16207", "#c2410c", "#b91c1c", "#be185d", "#475569"];

export const EsitoCustomEditor = ({ commessaId, esito, onSaved, onCancel }) => {
  const [nome, setNome] = useState(esito?.nome || "");
  const [colore, setColore] = useState(esito?.colore || COLORI[0]);
  const [chiude, setChiude] = useState(esito?.chiude ?? true);
  const [saving, setSaving] = useState(false);
  const { toast } = useToast();

  const save = async (ev) => {
    ev.preventDefault();
    setSaving(true);
    try {
      const body = { nome, colore, chiude };
      if (esito) await axios.put(`${API}/segnalazioni/esiti-custom/${esito.id}`, body);
      else await axios.post(`${API}/segnalazioni/esiti-custom`, { ...body, commessa_id: commessaId });
      toast({ title: esito ? "Esito aggiornato" : "Esito aggiunto" });
      onSaved();
    } catch (e) {
      toast({ title: "Errore", description: errMsg(e, "Impossibile salvare l'esito"), variant: "destructive" });
      setSaving(false);
    }
  };

  return (
    <form onSubmit={save} className="space-y-4 border rounded-lg p-4 bg-slate-50" data-testid="esito-custom-form">
      <div>
        <Label htmlFor="esito-custom-nome">{esito ? "Modifica esito" : "Nuovo esito"}</Label>
        <Input id="esito-custom-nome" className="mt-1 bg-white" maxLength={40} placeholder="Es. Da richiamare" value={nome} onChange={(e) => setNome(e.target.value)} data-testid="esito-custom-nome-input" />
      </div>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Colore">
        {COLORI.map((c) => (
          <button key={c} type="button" aria-label={`Colore ${c}`} aria-pressed={colore === c} onClick={() => setColore(c)} style={{ backgroundColor: c }}
            className={`w-8 h-8 rounded-full ${colore === c ? "ring-2 ring-offset-2 ring-slate-500" : ""}`} data-testid={`esito-custom-colore-${c.slice(1)}`} />
        ))}
      </div>
      <label className="flex items-center gap-3 text-sm cursor-pointer">
        <Switch checked={chiude} onCheckedChange={setChiude} data-testid="esito-custom-chiude-switch" />
        <span><b>Chiude la segnalazione</b><br /><span className="text-slate-500">{chiude ? "Dopo il salvataggio si libera dall'operatore." : "Resta in carico all'operatore, come \"In lavorazione\"."}</span></span>
      </label>
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={saving || !nome.trim()} data-testid="esito-custom-save-btn">{saving ? "Salvataggio..." : esito ? "Salva modifiche" : "Aggiungi esito"}</Button>
        {esito && <Button type="button" size="sm" variant="ghost" onClick={onCancel} data-testid="esito-custom-cancel-btn">Annulla</Button>}
      </div>
    </form>
  );
};
