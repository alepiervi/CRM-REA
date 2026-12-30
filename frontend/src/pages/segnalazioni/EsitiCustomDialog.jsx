import React, { useState } from "react";
import axios from "axios";
import { Pencil, Trash2 } from "lucide-react";
import { Button } from "../../components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "../../components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../../components/ui/select";
import { useToast } from "../../hooks/use-toast";
import { EsitoBadge } from "./EsitoBadge";
import { EsitoCustomEditor } from "./EsitoCustomEditor";
import { API, errMsg } from "./shared";

export const EsitiCustomDialog = ({ open, onClose, commesse, esiti, onChanged }) => {
  const [commessaId, setCommessaId] = useState("");
  const [editing, setEditing] = useState(null);
  const [version, setVersion] = useState(0);
  const { toast } = useToast();
  const lista = esiti.filter((e) => e.commessa_id === commessaId);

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
          <DialogTitle>Esiti delle segnalazioni</DialogTitle>
          <DialogDescription>Si aggiungono a OK, KO, NR e In lavorazione, solo per la commessa scelta e solo nelle segnalazioni.</DialogDescription>
        </DialogHeader>
        <Select value={commessaId} onValueChange={(v) => { setCommessaId(v); setEditing(null); }}>
          <SelectTrigger data-testid="esiti-custom-commessa-select"><SelectValue placeholder="Seleziona commessa" /></SelectTrigger>
          <SelectContent>{commesse.map((c) => <SelectItem key={c.id} value={c.id}>{c.nome}</SelectItem>)}</SelectContent>
        </Select>
        {commessaId && (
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
            <EsitoCustomEditor key={`${commessaId}-${editing?.id || "new"}-${version}`} commessaId={commessaId} esito={editing} onSaved={saved} onCancel={() => setEditing(null)} />
          </>
        )}
      </DialogContent>
    </Dialog>
  );
};
