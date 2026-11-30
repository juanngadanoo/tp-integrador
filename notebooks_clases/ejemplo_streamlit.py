import streamlit as st

st.title("Ejemplo mínimo de Streamlit")

nombre = st.text_input("¿Cómo te llamás?")
if st.button("Saludar"):
    st.write(f"¡Hola, {nombre}!")
