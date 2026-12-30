import React, { useState } from "react";
import axios from "axios";
import { Pencil, Trash2 } from "lucide-react";
import { Button } from "../../components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "../../components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../../components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../components/ui/tabs";
import { useToast } from "../../hooks/use-toast";
import { EsitoBadge } from "./EsitoBadge";
import { CommesseAbilitateForm } from "./CommesseAbilitateForm";
import { EsitoCustomEditor } from "./EsitoCustomEditor";
import { API, errMsg } from "./shared";

export const EsitiCustomDialog = ({ open, onClose, commesse, commesseTutte, esiti, onChanged }) => {
  const [commessaId, setCommessaId] = useState("");
  const [tab, setTab] = useState("commesse");
  const [editing, setEditing] = useState(null);
  const [version, setVersion] = useState(0);
  const { toast } = useToast();
  const selezionata = commesse.some((c) => c.id === commessaId) ? commessaId : "";
  const lista = esiti.filter((e) => e.commessa_id === selezionata);

  const saved = () => { setEditing(null); setVersion((v) => v + 1); onChanged(); };

  const remove = async (e) => {
    if (!window.confirm(`Eliminare l'esito "${e.nome}"? Le segnalazioni che lo hanno già lo mantengono.`)) return;
    try {
      await axios.delete(`${API}/segnalazioni/esiti-custom/${e.id}`);
      toast({ title: "Esito eliminato" });
      saved();
    } catch (err) {
      toast({ title: "Errore", description: errMsg(err, "Impossibile eliminare l'esito"), variant: "destructive" });
    }
  };

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="w-[95vw] max-w-lg max-h-[90vh] overflow-y-auto" data-testid="esiti-custom-dialog">
        <DialogHeader>
          <DialogTitle>Commesse ed esiti dei Segnalatori</DialogTitle>
          <DialogDescription>Valgono solo per le segnalazioni, non per il resto del CRM.</DialogDescription>
        </DialogHeader>
        <Tabs value={tab} onValueChange={setTab}>
          <TabsList className="grid grid-cols-2">
            <TabsTrigger value="commesse" data-testid="tab-commesse-abilitate">1. Commesse</TabsTrigger>
            <TabsTrigger value="esiti" data-testid="tab-esiti-custom">2. Esiti</TabsTrigger>
          </TabsList>
          <TabsContent value="commesse">
            <CommesseAbilitateForm tutte={commesseTutte} abilitate={commesse.map((c) => c.id)} onSaved={() => { onChanged(); setTab("esiti"); }} />
          </TabsContent>
          <TabsContent value="esiti" className="space-y-4">
        <p className="text-sm text-slate-500">Si aggiungono a OK, KO, NR e In lavorazione per la commessa scelta.</p>
        <Select value={selezionata} onValueChange={(v) => { setCommessaId(v); setEditing(null); }}>
          <SelectTrigger data-testid="esiti-custom-commessa-select"><SelectValue placeholder="Seleziona commessa" /></SelectTrigger>
          <SelectContent>{commesse.map((c) => <SelectItem key={c.id} value={c.id}>{c.nome}</SelectItem>)}</SelectContent>
        </Select>
        {selezionata && (
          <>
            <ul className="divide-y border rounded-lg" data-testid="esiti-custom-list">
              {lista.length === 0 && <li className="p-3 text-sm text-slate-500">Nessun esito personalizzato per questa commessa.</li>}
              {lista.map((e) => (
                <li key={e.id} className="flex items-center gap-2 p-2 pl-3" data-testid={`esito-custom-row-${e.id}`}>
                  <div className="flex-1 min-w-0"><EsitoBadge esito={e.nome} colore={e.colore} /><p className="text-xs text-slate-500 mt-1">{e.chiude ? "Chiude la segnalazione" : "Resta in carico"}</p></div>
                  <Button size="icon" variant="ghost" aria-label={`Modifica ${e.nome}`} onClick={() => setEditing(e)} data-testid={`esito-custom-edit-${e.id}`}><Pencil className="w-4 h-4" /></Button>
                  <Button size="icon" variant="ghost" aria-label={`Elimina ${e.nome}`} onClick={() => remove(e)} data-testid={`esito-custom-delete-${e.id}`}><Trash2 className="w-4 h-4 text-red-600" /></Button>
                </li>
              ))}
            </ul>
            <EsitoCustomEditor key={`${selezionata}-${editing?.id || "new"}-${version}`} commessaId={selezionata} esito={editing} onSaved={saved} onCancel={() => setEditing(null)} />
          </>
        )}
          </TabsContent>
        </Tabs>
      </DialogContent>
    </Dialog>
  );
};
