"""Pantallas del inquilino sobre alquiler: «Mis solicitudes» y «Mi piso» (su casa, compañeros y candidatos)."""
from html import escape

import streamlit as st

from rentflow import db, matching, rentals
from rentflow.ui.components import (
    habit_line,
    person_header,
    rating_line,
    request_badge,
    room_badges,
    room_facts,
    room_gallery,
    room_photo,
    verified_badge,
    votes_text,
)
from rentflow.ui.maps import rooms_deck
from rentflow.ui.navigation import PAGE_MATCHES, PAGE_MY_FLAT, flash, go, open_chat, open_direct
from rentflow.ui.theme import ICON, badge, badges, empty_state

# ---------------------------------------------------------------- Mis solicitudes


def page_my_requests(user):
    st.title("Mis solicitudes")
    reqs = db.requests_of_tenant(user["id"])
    if not reqs:
        empty_state("Todavía no has solicitado ninguna habitación. Ábrela desde tus matches y pulsa «Solicitar».",
                    lambda: st.button("Ver mis matches", on_click=go, args=(PAGE_MATCHES,)))
        return

    pending = sum(r["status"] == "pendiente" for r in reqs)
    st.caption(f"{len(reqs)} solicitudes · {pending} pendientes. El casero decide; los compañeros del piso "
               "dan su opinión antes.")
    for req in reqs:
        request_card(user, req)


def request_card(user, req):
    room = db.get_room(req["room_id"])
    with st.container(border=True, key=f"cardreq{req['id']}"):
        c0, c1, c2 = st.columns([1.1, 4, 1.4], vertical_alignment="center")
        with c0:
            room_photo(room, key=f"thumbreq{req['id']}")
        with c1:
            st.markdown(f"**{escape(room['title'])}** {request_badge(req['status'])}", unsafe_allow_html=True)
            st.caption(room_facts(room))
            detail = f"Enviada el {req['created_at'][:10]} · entrada {req['move_in']} · {req['months']} meses"
            if req["status"] == "pendiente":
                detail += " · " + votes_text(req["id"], names=False)
            st.caption(detail)
            if req["note"]:
                st.caption(f"_{req['note']}_")
        with c2:
            if req["status"] == "aceptada" and room["tenant_id"] == user["id"]:
                st.button("Ir a mi piso", key=f"flat{req['id']}", width="stretch",
                          on_click=go, args=(PAGE_MY_FLAT,))
            elif room["active"]:
                st.button("Ver habitación", key=f"see{req['id']}", width="stretch",
                          on_click=go, args=(PAGE_MATCHES,), kwargs={"selected_room": room["id"]})
            st.button("Chat", icon=ICON["chat"], key=f"chatreq{req['id']}", type="tertiary",
                      on_click=open_chat, args=(room["id"], user["id"]))
            if req["status"] == "pendiente":
                st.button("Retirar", key=f"wd{req['id']}", type="tertiary",
                          on_click=withdraw, args=(req["id"], user["id"]))


def withdraw(request_id, tenant_id):
    try:
        rentals.withdraw_request(request_id, tenant_id)
        flash("Solicitud retirada")
    except rentals.RentalError as e:
        flash(str(e))


# ---------------------------------------------------------------- Mi piso
# Un «piso» = una habitación publicada + quien la ocupa + los compañeros (room_members). «Mi piso» es igual
# para quien ocupa la habitación y para los compañeros; solo cambian la insignia y la pestaña de solicitudes.

ROLE_BADGE = {"ocupante": ("Tu habitación", "verified"), "compañero": ("Vives aquí", "brand")}


def page_my_flat(user):
    st.title("Mi piso")
    homes = db.homes_of(user["id"])
    if not homes:
        empty_state("Todavía no vives en ningún piso de RentFlow. Cuando un casero acepte tu solicitud, "
                    "lo verás aquí.",
                    lambda: st.button("Ver mis matches", on_click=go, args=(PAGE_MATCHES,)))
        return

    home = homes[0]
    if len(homes) > 1:  # raro: vive en más de un piso de RentFlow
        names = {h["id"]: f"{h['zone']} · {h['title']}" for h in homes}
        chosen = st.selectbox("Piso", list(names), format_func=names.get, label_visibility="collapsed")
        home = next(h for h in homes if h["id"] == chosen)

    residents = db.residents_of_room(home["id"])
    housemates = [r for r in residents if r["id"] != user["id"]]
    flat_header(user, home, residents)

    pending = (db.requests_for_room(home["id"])
               if home["my_role"] == "compañero" and not home["tenant_id"] else [])
    labels = [f"Compañeros ({len(housemates)})"]
    if home["my_role"] == "compañero" and not home["tenant_id"]:
        labels.append(f"Solicitudes ({len(pending)})")
    labels.append("El piso")
    tabs = dict(zip(labels, st.tabs(labels), strict=True))

    with tabs[labels[0]]:
        housemates_grid(user, housemates)
    if len(labels) == 3:
        with tabs[labels[1]]:
            st.caption("Quieren entrar en la habitación libre de tu piso. Opina: el casero ve vuestra opinión "
                       "antes de decidir.")
            if not pending:
                st.caption("No hay solicitudes pendientes ahora mismo.")
            for req in pending:
                candidate_card(user, req)
    with tabs["El piso"]:
        flat_info(home)


def flat_header(user, home, residents):
    """Cabecera: el piso, mi papel en él, el estado de la habitación y cómo contactar con el casero."""
    landlord = db.get_user(home["landlord_id"])
    label, kind = ROLE_BADGE[home["my_role"]]
    with st.container(border=True, key="cardhome"):
        c0, c1, c2 = st.columns([1.2, 3.6, 1.6], vertical_alignment="center")
        with c0:
            room_photo(home, key="thumbhome")
        with c1:
            st.markdown(f"**Tu piso en {escape(home['zone'])}** {badge(label, kind)}", unsafe_allow_html=True)
            st.caption(f"{ICON['mates']} {len(residents)} personas viven aquí · " + flat_status(user, home))
            person_header(landlord, " · casero")
            rating_line(landlord["id"])
        with c2:
            if home["tenant_id"]:  # el chat de la casa: el del ocupante, con el casero y todos los compañeros
                st.button("Chat de la casa", icon=ICON["chat"], key="chathome", width="stretch",
                          on_click=open_chat, args=(home["id"], home["tenant_id"]),
                          help="Con el casero y todos los que vivís en el piso")
            st.button("Mensaje al casero", icon=":material/mail:", key="dmhome", type="tertiary", width="stretch",
                      on_click=open_direct, args=(user["id"], landlord["id"]),
                      help="Conversación privada: solo tú y el casero")


def flat_status(user, home):
    """Una línea sobre la habitación del anuncio según quién mira."""
    if home["my_role"] == "ocupante":
        req = db.latest_request(home["id"], user["id"])
        since = req["decided_at"][:10] if req and req["status"] == "aceptada" and req["decided_at"] else None
        return f"tu habitación: {home['price']} €/mes" + (f" · desde el {since}" if since else "")
    if home["tenant_id"]:
        occupant = db.get_user(home["tenant_id"])
        return f"la habitación del anuncio ya la ocupa {occupant['name'].split()[0]}"
    if home["active"]:
        n = len(db.requests_for_room(home["id"]))
        return f"hay una habitación libre publicada · {n} solicitudes"
    return "hay una habitación libre (anuncio pausado)"


def housemates_grid(user, housemates):
    if not housemates:
        st.caption("De momento vives solo en este piso.")
        return
    my_prefs = db.get_preferences(user["id"])
    cols = st.columns(3)
    for i, m in enumerate(housemates):
        p = db.get_preferences(m["id"])
        with cols[i % 3], st.container(border=True, key=f"cardhm{m['id']}"):
            arrived = f" · llegó el {m['since'][:10]}" if m["kind"] == "ocupante" and m["since"] else ""
            person_header(m, f", {m['age']}")
            st.caption(f"{m['occupation']} · de {m['origin']}{arrived}")
            if m["bio"]:
                st.caption(f"_{m['bio']}_")
            if p and my_prefs:
                st.caption(f"Afinidad de hábitos contigo: **{matching.pair_affinity(my_prefs, p)} %**  \n"
                           + habit_line(p))
            rating_line(m["id"])
            st.button("Enviar mensaje", icon=":material/mail:", key=f"dmhm{m['id']}", type="tertiary",
                      on_click=open_direct, args=(user["id"], m["id"]))


def flat_info(home):
    """Pestaña «El piso»: fotos, descripción, normas y ubicación aproximada."""
    left, right = st.columns([3, 2], gap="large")
    with left:
        room_gallery(home)
    with right:
        st.caption(room_facts(home, with_bathroom=True))
        if home["description"]:
            st.write(home["description"])
        rules = [
            "se puede fumar" if home["smoking_allowed"] else "no se fuma",
            "se admiten mascotas" if home["pets_allowed"] else "sin mascotas",
        ]
        st.caption("Normas: " + " · ".join(rules))
        badges(room_badges(home))
        st.caption(f"{ICON['zone']} Ubicación aproximada · {home['zone']}")
        st.pydeck_chart(rooms_deck([{"room": home, "score": None}], zoom=14, show_scores=False), height=170,
                        key=f"flatmap{home['id']}")


def candidate_card(user, req):
    cand = db.get_user(req["tenant_id"])
    cp, mp = db.get_preferences(cand["id"]), db.get_preferences(user["id"])
    my_vote = next((v["vote"] for v in db.votes_for(req["id"]) if v["user_id"] == user["id"]), None)
    with st.container(border=True, key=f"cardcand{req['id']}"):
        c1, c2 = st.columns([4, 1.5], vertical_alignment="center")
        with c1:
            st.markdown(f"**{escape(cand['name'])}**, {cand['age']} {verified_badge(cand)}",
                        unsafe_allow_html=True)
            st.caption(f"{cand['occupation']} · de {cand['origin']} · entrada {req['move_in']} · "
                       f"{req['months']} meses")
            if cand["bio"]:
                st.caption(f"_{cand['bio']}_")
            if req["message"]:
                st.caption(f"«{req['message']}»")
            if cp and mp:
                st.caption(f"Afinidad de hábitos contigo: **{matching.pair_affinity(mp, cp)} %** · "
                           + habit_line(cp))
            rating_line(cand["id"])
            st.button(f"Enviar mensaje a {cand['name'].split()[0]}", icon=":material/mail:", key=f"dmcand{req['id']}",
                      type="tertiary", on_click=open_direct, args=(user["id"], cand["id"]))
        with c2:
            if my_vote:
                badges([badge("Te encaja" if my_vote == 1 else "No te encaja",
                              "verified" if my_vote == 1 else "muted")])
            st.button("Me encaja", icon=":material/thumb_up:", key=f"up{req['id']}", width="stretch",
                      disabled=my_vote == 1, on_click=cast_vote, args=(req["id"], user["id"], 1))
            st.button("No me encaja", icon=":material/thumb_down:", key=f"down{req['id']}", type="tertiary",
                      disabled=my_vote == -1, on_click=cast_vote, args=(req["id"], user["id"], -1))


def cast_vote(request_id, user_id, value):
    try:
        rentals.vote(request_id, user_id, value)
        flash("Opinión guardada. El casero la verá al decidir.")
    except rentals.RentalError as e:
        flash(str(e))
