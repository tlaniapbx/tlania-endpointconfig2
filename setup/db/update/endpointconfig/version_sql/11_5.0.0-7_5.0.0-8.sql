/* Prefijos MAC actuales de Grandstream: los teléfonos GXP16xx usan C0:74:AD; sin él el
   network scan saw them but discarded them (found with a real GXP1610). */
INSERT INTO `mac_prefix` (`mac_prefix`, `description`, `id_manufacturer`) VALUES
('C0:74:AD', 'Grandstream', (SELECT `id` FROM manufacturer WHERE `name` = 'Grandstream')),
('EC:74:D7', 'Grandstream', (SELECT `id` FROM manufacturer WHERE `name` = 'Grandstream'));

/* modelos GXP16xx (el GXP1625 ya era conocido) */
INSERT INTO `model` (`id_manufacturer`, `name`, `description`, `max_accounts`, `static_ip_supported`, `dynamic_ip_supported`, `static_prov_supported`) VALUES
((SELECT `id` FROM manufacturer WHERE `name` = 'Grandstream'), 'GXP1610', 'GXP1610', '2', '1', '1', '1');
INSERT INTO `model` (`id_manufacturer`, `name`, `description`, `max_accounts`, `static_ip_supported`, `dynamic_ip_supported`, `static_prov_supported`) VALUES
((SELECT `id` FROM manufacturer WHERE `name` = 'Grandstream'), 'GXP1615', 'GXP1615', '2', '1', '1', '1');
INSERT INTO `model` (`id_manufacturer`, `name`, `description`, `max_accounts`, `static_ip_supported`, `dynamic_ip_supported`, `static_prov_supported`) VALUES
((SELECT `id` FROM manufacturer WHERE `name` = 'Grandstream'), 'GXP1620', 'GXP1620', '2', '1', '1', '1');
INSERT INTO `model` (`id_manufacturer`, `name`, `description`, `max_accounts`, `static_ip_supported`, `dynamic_ip_supported`, `static_prov_supported`) VALUES
((SELECT `id` FROM manufacturer WHERE `name` = 'Grandstream'), 'GXP1628', 'GXP1628', '2', '1', '1', '1');
INSERT INTO `model` (`id_manufacturer`, `name`, `description`, `max_accounts`, `static_ip_supported`, `dynamic_ip_supported`, `static_prov_supported`) VALUES
((SELECT `id` FROM manufacturer WHERE `name` = 'Grandstream'), 'GXP1630', 'GXP1630', '3', '1', '1', '1');
INSERT INTO `model_properties` (`id_model`, `property_key`, `property_value`) VALUES
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1610'), 'max_sip_accounts', '2'),
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1610'), 'max_iax2_accounts', '0'),
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1610'), 'http_username', 'admin'),
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1610'), 'http_password', 'admin');
INSERT INTO `model_properties` (`id_model`, `property_key`, `property_value`) VALUES
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1615'), 'max_sip_accounts', '2'),
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1615'), 'max_iax2_accounts', '0'),
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1615'), 'http_username', 'admin'),
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1615'), 'http_password', 'admin');
INSERT INTO `model_properties` (`id_model`, `property_key`, `property_value`) VALUES
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1620'), 'max_sip_accounts', '2'),
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1620'), 'max_iax2_accounts', '0'),
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1620'), 'http_username', 'admin'),
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1620'), 'http_password', 'admin');
INSERT INTO `model_properties` (`id_model`, `property_key`, `property_value`) VALUES
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1628'), 'max_sip_accounts', '2'),
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1628'), 'max_iax2_accounts', '0'),
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1628'), 'http_username', 'admin'),
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1628'), 'http_password', 'admin');
INSERT INTO `model_properties` (`id_model`, `property_key`, `property_value`) VALUES
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1630'), 'max_sip_accounts', '3'),
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1630'), 'max_iax2_accounts', '0'),
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1630'), 'http_username', 'admin'),
((SELECT model.id FROM manufacturer, model WHERE manufacturer.id = model.id_manufacturer AND manufacturer.name = 'Grandstream' AND model.name = 'GXP1630'), 'http_password', 'admin');
