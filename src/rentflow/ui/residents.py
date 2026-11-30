"""Pantalla del casero «Mis inquilinos»: quién vive en sus pisos, escribirles y darles de baja."""
from html import escape

import streamlit as st

from rentflow import db, rentals
from rentflow.ui.components import person_header, room_photo
from rentflow.ui.navigation import PAGE_MY_ROOMS, flash, go, open_chat, open_direct
from rentflow.ui.theme import ICON, badge, empty_state

KIND_LABEL = {
    "ocupante": ("Inquilino de la habitación", "verified"),
    "compañero": ("Compañero del piso", "brand"),
}


def page_residents(user):
    st.title("Mis inquilinos")
    rooms = db.rooms_of_landlord(user["id"])
    residents = db.residents_of_landlord(user["id"])

    # Ojo: los compañeros ocupan habitaciones del piso que no se anuncian; «alquilada» solo se refiere a
    # las habitaciones anunciadas que alguien ha conseguido con una solicitud aceptada.
    people = {r["id"] for r in residents}
    via_rentflow = {r["id"] for r in residents if r["kind"] == "ocupante"}
    rented = sum(1 for r in rooms if r["tenant_id"])
    free = sum(1 for r in rooms if not r["tenant_id"] and r["active"])
    paused = len(rooms) - rented - free
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Inquilinos", len(people), border=True,
              help="Todas las personas que viven en tus pisos: compañeros e inquilinos que han entrado con RentFlow")
    c2.metric("Con RentFlow", len(via_rentflow), border=True,
              help="Entraron en una habitación anunciada al aceptar su solicitud")
    c3.metric("Anuncios libres", free, border=True, help="Habitaciones publicadas y recibiendo solicitudes")
    c4.metric("Solicitudes", db.count_pending_requests_of_landlord(user["id"]), border=True,
              help="Pendientes; se gestionan en «Mis habitaciones»")
    st.caption(f"{len(people)} personas viven en tus pisos: {len(people) - len(via_rentflow)} ya vivían allí y "
               f"{len(via_rentflow)} han entrado con RentFlow. De tus {len(rooms)} anuncios: {rented} alquilados, "
               f"{free} libres, {paused} pausados.")

    if not residents:
        empty_state("Todavía no vive nadie en tus pisos. Cuando aceptes una solicitud, lo verás aquí.",
                    lambda: st.button("Ver mis habitaciones", on_click=go, args=(PAGE_MY_ROOMS,)))
        return

    by_room = {}
    for r in residents:
        by_room.setdefault(r["room_id"], []).append(r)
    for room in rooms:  # mismo orden que «Mis habitaciones»
        if room["id"] in by_room:
            flat_card(user, room, by_room[room["id"]])
    empty_flats = [r["title"] for r in rooms if r["id"] not in by_room]
    if empty_flats:
        st.caption("Sin nadie viviendo todavía: " + " · ".join(empty_flats))
    if pending := st.session_state.get("_remove_dialog"):
        remove_dialog(user, *pending)


def flat_status(room):
    if room["tenant_id"]:
        return badge("Alquilada", "verified")
    return badge("Habitación libre", "brand") if room["active"] else badge("Pausada", "muted")


def flat_card(user, room, people):
    """Un piso: cabecera con estado y chat de la casa, y una fila compacta por persona."""
    with st.container(border=True, key=f"cardres{room['id']}"):
        c0, c1, c2 = st.columns([1, 4.4, 1.6], vertical_alignment="center")
        with c0:
            room_photo(room, key=f"thumbres{room['id']}")
        with c1:
            st.markdown(f"**{escape(room['title'])}** {flat_status(room)}", unsafe_allow_html=True)
            st.caption(f"{ICON['mates']} {len(people)} personas · {ICON['zone']} {room['zone']} · "
                       f"{room['price']} €/mes")
        with c2:
            if room["tenant_id"]:
                st.button("Chat de la casa", icon=ICON["chat"], key=f"house{room['id']}", width="stretch",
                          on_click=open_chat, args=(room["id"], room["tenant_id"]),
                          help="Con todos los que viven en el piso")
        for i, person in enumerate(people):
            if i:
                st.divider()
            resident_row(user, room, person)


def resident_row(user, room, person):
    label, kind = KIND_LABEL[person["kind"]]
    c1, c2, c3 = st.columns([4.4, 1.3, 1.3], vertical_alignment="center")
    with c1:
        st.markdown(f"**{escape(person['name'])}**, {person['age']} {badge(label, kind)}",
                    unsafe_allow_html=True)
        info = f"{person['occupation']} · de {person['origin']}"
        if person["since"]:
            info += f" · desde el {person['since'][:10]}"
        avg, n = db.rating_of(person["id"])
        info += f" · ★ {str(avg).replace('.', ',')} ({n})" if avg else " · sin reseñas"
        st.caption(info)
    c2.button("Mensaje", icon=":material/mail:", key=f"wr{room['id']}_{person['id']}", width="stretch",
              on_click=open_direct, args=(user["id"], person["id"]),
              help="Conversación privada: solo tú y esta persona")
    c3.button("Dar de baja", icon=":material/person_remove:", key=f"rm{room['id']}_{person['id']}",
              type="tertiary", width="stretch",
              on_click=lambda: st.session_state.update(_remove_dialog=(room["id"], person["id"])))


@st.dialog("Dar de baja", on_dismiss=lambda: st.session_state.pop("_remove_dialog", None))
def remove_dialog(user, room_id, person_id):
    # La marca _remove_dialog mantiene el diálogo abierto; se borra al confirmar, cancelar o cerrarlo
    room, person = db.get_room(room_id), db.get_user(person_id)
    occupant = room["tenant_id"] == person_id
    person_header(person)
    st.caption(
        f"Dejará de figurar en «{room['title']}». "
        + ("La habitación volverá a publicarse y a recibir solicitudes." if occupant else
           "Cambia la compatibilidad de esa habitación con todos los inquilinos, porque se compara con los "
           "compañeros que viven en el piso.")
        + " Recibirá un aviso en el chat.")
    note = st.text_input("Motivo (opcional)", placeholder="Fin del contrato, se muda…")
    c1, c2 = st.columns(2)
    if c1.button("Dar de baja", type="primary", width="stretch"):
        try:
            rentals.remove_resident(user["id"], room_id, person_id, note)
        except rentals.RentalError as e:
            st.error(str(e))
        else:
            st.session_state.pop("_remove_dialog", None)
            flash(f"{person['name']} ya no vive en «{room['title']}»")
            st.rerun()
    if c2.button("Cancelar", width="stretch"):
        st.session_state.pop("_remove_dialog", None)
        st.rerun()
