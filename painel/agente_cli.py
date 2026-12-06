"""Linha de comando do disjuntor do agente (ver agente/disjuntor.py).

    python agente_cli.py status    # aberto ou fechado, motivo e horário de reabertura
    python agente_cli.py reabrir   # reabre o agente já, depois de recarregar os créditos
"""
import sys

from agente.disjuntor import Disjuntor


def main(argv=None):
    comando = (argv if argv is not None else sys.argv[1:]) or ["status"]
    disjuntor = Disjuntor()
    if comando[0] == "reabrir":
        disjuntor.fechar()
        print("Agente reaberto.")
        return 0
    if comando[0] == "status":
        estado = disjuntor.estado()
        if estado is None:
            print("Agente aberto.")
        else:
            print(f"Agente fechado desde {estado['desde']} até {estado['reabre_em']}: {estado['motivo']}")
        return 0
    print("Uso: python agente_cli.py [status|reabrir]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
