"""Navigate the product flow or its explicitly separate catalogue examples."""
def navigate(app, section):
    if section in app.radio(key='section').options:
        app.radio(key='section').set_value(section).run()
    else:
        app.radio(key='section').set_value('Каталог и примеры').run()
        app.selectbox(key='extra_section').set_value(section).run()
    return app
