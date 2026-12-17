import copy

from PySide6.QtCore import QTimer,Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QDialog,QMessageBox,QWidget

from pricelisthandler.app import MainWindow,apply_theme
from pricelisthandler.dialogs import BulkDialog,DictionaryDialog,ExportHistoryDialog,TransferDialog
from pricelisthandler.widgets import ProductModel,fill_tooltips


def make_window(store,oid):
    window=MainWindow(store,check_updates=False,recover=False)
    # Startup recovery is tested at the storage boundary; avoid modal prompts here.
    window.startup=lambda:None
    window.open_order(oid)
    return window


def test_enter_quantity_clears_search_and_focuses(store,book,qapp):
    oid=store.create('UI',book)
    window=make_window(store,oid)
    window.show()
    window.query.setText('буренка')
    window.result_model.set_products([book.by_code['00000016700']],{})
    index=window.result_model.index(0,7)
    window.results.setCurrentIndex(index)
    window.results.setFocus()
    window.results.edit(index)
    qapp.processEvents()
    editor=QApplication.focusWidget()
    QTest.keyClicks(editor,'20')
    QTest.keyClick(editor,Qt.Key.Key_Return)
    QTest.qWait(30)
    assert store.get(oid)['state']['items']['00000016700']=='20'
    assert window.query.text()==''
    assert QApplication.focusWidget() is window.query
    window.close()


def test_duplicate_add_final_stock_checked(store,book,qapp):
    oid=store.create('duplicate',book)
    window=make_window(store,oid)
    window.set_quantity('00000016700','60')
    def choose_add():
        box=QApplication.activeModalWidget()
        if isinstance(box,QMessageBox):
            next(b for b in box.buttons() if b.text()=='Прибавить').click()
    def close_error():
        box=QApplication.activeModalWidget()
        if isinstance(box,QMessageBox):
            box.accept()
    QTimer.singleShot(5,choose_add)
    QTimer.singleShot(15,close_error)
    window.add_quantity('00000016700','20')
    assert store.get(oid)['state']['items']['00000016700']=='60'
    window.close()


def test_bulk_dialog_persists_text_and_quantity(store,book,qapp):
    oid=store.create('bulk-ui',book)
    dialog=BulkDialog(store,oid)
    dialog.text.setPlainText('00000016700:20\nнепонятная строка')
    dialog.parse()
    dialog.grid.item(0,3).setText('30')
    dialog.accept()
    state=store.get(oid)['state']
    assert state['bulk'][0]['qty']=='30'
    dialog=BulkDialog(store,oid)
    assert dialog.text.toPlainText()=='00000016700:20\nнепонятная строка'
    assert dialog.grid.item(0,3).text()=='30'
    dialog.accept()


def test_themes_dialogs_and_tooltips(store,book,qapp):
    oid=store.create('themes',book)
    window=make_window(store,oid)
    for theme in ['light','dark','system']:
        apply_theme(qapp,theme)
        qapp.processEvents()
    dialogs=[BulkDialog(store,oid,window),DictionaryDialog(store,book,window),ExportHistoryDialog(store,parent=window),TransferDialog(store,oid,book,window)]
    for dialog in dialogs:
        fill_tooltips(dialog)
        assert all(w.toolTip() for w in dialog.findChildren(QWidget))
        dialog.reject()
    window.close()


def test_bulk_missing_price_warning_is_visible(store,book,qapp):
    oid=store.create('price-warning',book)
    dialog=BulkDialog(store,oid)
    dialog.text.setPlainText('00000000003:5')
    dialog.parse()
    assert 'сумма неполная' in dialog.grid.item(0,7).text()
    dialog.accept()


def click_editor_tab(window,index,qapp):
    QTest.mouseClick(window.editor_tabs,Qt.MouseButton.LeftButton,
                     pos=window.editor_tabs.tabRect(index).center())
    qapp.processEvents()


def wait_for_search(window,qapp):
    from time import monotonic
    deadline=monotonic()+3
    while window.search_timer.isActive() or window.jobs:
        if monotonic()>deadline:
            raise AssertionError('Background search did not finish')
        QTest.qWait(20)
        qapp.processEvents()


def test_editor_tabs_preserve_search_and_order(store,book,qapp):
    oid=store.create('Tabbed order',book)
    window=make_window(store,oid)
    try:
        window.show()
        window.query.setText('томат')
        window.available.setChecked(True)
        wait_for_search(window,qapp)
        assert window.price_panel.isVisible() and not window.order_panel.isVisible()
        assert window.result_model.rowCount()>0
        assert window.total_label.isVisible() and window.preview_button.isVisible()
        assert not window.edit_button.isVisible() and not window.delete_button.isVisible()
        window.results.setCurrentIndex(window.result_model.index(0,0))
        result=window.results.currentIndex()
        model=window.result_model
        state=copy.deepcopy(store.get(oid))
        click_editor_tab(window,1,qapp)
        assert window.order_panel.isVisible() and not window.price_panel.isVisible()
        assert window.edit_button.isVisible() and window.delete_button.isVisible()
        assert window.total_label.isVisible() and window.preview_button.isVisible()
        click_editor_tab(window,0,qapp)
        assert window.results.model() is model
        assert window.results.currentIndex()==result
        assert window.query.text()=='томат' and window.available.isChecked()
        assert store.get(oid)==state
        click_editor_tab(window,2,qapp)
        assert window.price_panel.isVisible() and window.order_panel.isVisible()
        window.editor_splitter.setSizes([250,500])
        qapp.processEvents()
        before=window.editor_splitter.sizes()
        click_editor_tab(window,0,qapp)
        click_editor_tab(window,2,qapp)
        assert all(abs(a-b)<=3 for a,b in zip(before,window.editor_splitter.sizes()))
    finally:
        window.close()


def test_editor_tabs_updates_and_undo(store,book,qapp):
    oid=store.create('Changes in tabs',book)
    window=make_window(store,oid)
    try:
        window.show()
        code='00000016700'
        wait_for_search(window,qapp)
        window.add_quantity(code,'20')
        wait_for_search(window,qapp)
        assert window.result_model.items[code]=='20'
        click_editor_tab(window,1,qapp)
        assert window.order_grid.rowCount()==1
        assert window.order_grid.item(0,4).text()=='20'
        window.order_grid.item(0,4).setText('30')
        wait_for_search(window,qapp)
        assert store.get(oid)['state']['items'][code]=='30'
        click_editor_tab(window,0,qapp)
        assert window.result_model.items[code]=='30'
        window.undo(-1)
        wait_for_search(window,qapp)
        click_editor_tab(window,1,qapp)
        assert window.order_grid.item(0,4).text()=='20'
        window.undo(1)
        wait_for_search(window,qapp)
        assert window.order_grid.item(0,4).text()=='30'
        window.order_grid.selectRow(0)
        window.delete_button.click()
        wait_for_search(window,qapp)
        assert window.order_grid.rowCount()==0
        click_editor_tab(window,0,qapp)
        assert code not in window.result_model.items
    finally:
        window.close()


def test_editor_view_persists_and_ctrl_f_reveals_price(store,book,qapp):
    oid=store.create('Remembered view',book)
    window=make_window(store,oid)
    window.show()
    click_editor_tab(window,1,qapp)
    wait_for_search(window,qapp)
    window.close()
    window=make_window(store,oid)
    try:
        window.show()
        wait_for_search(window,qapp)
        assert window.editor_tabs.currentIndex()==1
        assert window.order_panel.isVisible() and not window.price_panel.isVisible()
        QTest.keyClick(window,Qt.Key.Key_F,Qt.KeyboardModifier.ControlModifier)
        qapp.processEvents()
        assert window.editor_tabs.currentIndex()==0
        assert QApplication.focusWidget() is window.query
        assert window.price_panel.isVisible()
    finally:
        window.close()


def test_readonly_order_tabs(store,book,qapp):
    oid=store.create('Read-only tabs',book)
    store.trash(oid)
    window=make_window(store,oid)
    try:
        window.show()
        wait_for_search(window,qapp)
        assert window.readonly
        assert not window.result_model.flags(window.result_model.index(0,7)) & Qt.ItemFlag.ItemIsEditable
        click_editor_tab(window,1,qapp)
        assert not window.edit_button.isEnabled() and not window.delete_button.isEnabled()
        assert window.preview_button.isEnabled()
        click_editor_tab(window,2,qapp)
        assert window.price_panel.isVisible() and window.order_panel.isVisible()
        assert not window.edit_button.isEnabled()
        assert store.get(oid)['status']=='trash'
    finally:
        window.close()
