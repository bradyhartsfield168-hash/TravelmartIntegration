// Пункты бокового меню по роли — одно место правды для рамки приложения.
// Пункта «Создать заявку» здесь нет намеренно: меню отвечает на вопрос
// «где смотреть», а создание — действие, его кнопка живёт на странице «Заявки».

export interface MenuItem {
  key: string      // путь маршрута
  label: string
}

export function menuItemsFor(role: string | undefined): MenuItem[] {
  const items: MenuItem[] = [
    { key: '/', label: 'Заявки' },
    { key: '/employees', label: 'Справочник' },
  ]
  // Раздел показывает чужие заявки, адреса и настройки портала — обходит
  // разграничение видимости, поэтому только администратору.
  if (role === 'admin') items.push({ key: '/admin', label: 'Администрирование' })
  return items
}
