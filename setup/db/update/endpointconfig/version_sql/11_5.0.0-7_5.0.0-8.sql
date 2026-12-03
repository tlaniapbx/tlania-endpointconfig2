-- Tlania PBX
-- Open Source IP Telephony and Unified Communications
-- https://github.com/tlaniapbx
-- Based on Issabel 5
--
-- Copyright (C) 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
--
-- This program is free software; you can redistribute it and/or modify
-- it under the terms of the GNU General Public License as published by
-- the Free Software Foundation; either version 2 of the License, or
-- (at your option) any later version.
--
-- This program is distributed in the hope that it will be useful,
-- but WITHOUT ANY WARRANTY; without even the implied warranty of
-- MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
-- GNU General Public License for more details.
--
-- SPDX-FileCopyrightText: 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
-- SPDX-License-Identifier: GPL-2.0-or-later
/* Prefijos MAC actuales de Grandstream: los teléfonos GXP16xx usan C0:74:AD; sin él el
   el escaneo de red los vio pero los descartó (hallado con un GXP1610 real). */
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
