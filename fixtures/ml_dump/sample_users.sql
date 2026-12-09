-- MySQL dump 10.13  Distrib 8.0 (synthetic osu-toolkit fixture)
--
-- Table structure for table `sample_users`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
DROP TABLE IF EXISTS `sample_users`;
CREATE TABLE `sample_users` (
  `user_id` int unsigned NOT NULL,
  `username` varchar(32) NOT NULL,
  `user_warnings` tinyint NOT NULL DEFAULT '0',
  `user_type` tinyint NOT NULL DEFAULT '0',
  PRIMARY KEY (`user_id`),
  KEY `idx_username` (`username`,`user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci ROW_FORMAT=COMPRESSED;

LOCK TABLES `sample_users` WRITE;
/*!40000 ALTER TABLE `sample_users` DISABLE KEYS */;
INSERT INTO `sample_users` VALUES (700000,'ml_speed_0',0,0),(700001,'ml_precision_1',0,0),(700002,'ml_reader_2',0,0),(700003,'ml_all-round_3',0,0),(700004,'ml_speed_4',0,0),(700005,'ml_precision_5',0,0),(700006,'ml_reader_6',0,0),(700007,'ml_all-round_7',0,0),(700008,'ml_speed_8',0,0),(700009,'ml_precision_9',0,0),(700010,'ml_reader_10',0,0),(700011,'ml_all-round_11',0,0),(700012,'ml_speed_12',0,0),(700013,'ml_precision_13',0,0),(700014,'ml_reader_14',0,0),(700015,'ml_all-round_15',0,0),(700016,'ml_speed_16',0,0),(700017,'ml_precision_17',0,0),(700018,'ml_reader_18',0,0),(700019,'ml_all-round_19',0,0),(700020,'ml_speed_20',0,0),(700021,'ml_precision_21',0,0),(700022,'ml_reader_22',0,0),(700023,'ml_all-round_23',0,0),(700024,'ml_speed_24',0,0),(700025,'ml_precision_25',0,0),(700026,'ml_reader_26',0,0),(700027,'ml_all-round_27',0,0),(700028,'ml_speed_28',0,0),(700029,'ml_precision_29',0,0),(700030,'ml_reader_30',0,0),(700031,'ml_all-round_31',0,0),(700032,'ml_speed_32',0,0),(700033,'ml_precision_33',0,0),(700034,'ml_reader_34',0,0),(700035,'ml_all-round_35',0,0),(700036,'ml_speed_36',0,0),(700037,'ml_precision_37',0,0),(700038,'ml_reader_38',0,0),(700039,'ml_all-round_39',0,0),(700040,'ml_speed_40',0,0),(700041,'ml_precision_41',0,0),(700042,'ml_reader_42',0,0),(700043,'ml_all-round_43',0,0),(700044,'ml_speed_44',0,0),(700045,'ml_precision_45',0,0),(700046,'ml_reader_46',0,0),(700047,'ml_all-round_47',0,0),(700048,'ml_speed_48',0,0),(700049,'ml_precision_49',0,0),(700050,'ml_reader_50',0,0),(700051,'ml_all-round_51',0,0),(700052,'ml_speed_52',0,0),(700053,'ml_precision_53',0,0),(700054,'ml_reader_54',0,0),(700055,'ml_all-round_55',0,0),(700056,'ml_speed_56',0,0),(700057,'ml_precision_57',0,0),(700058,'ml_reader_58',0,0),(700059,'ml_all-round_59',0,0),(700060,'ml_speed_60',0,0),(700061,'ml_precision_61',0,0),(700062,'ml_reader_62',0,0),(700063,'ml_all-round_63',0,0),(700064,'ml_speed_64',0,0),(700065,'ml_precision_65',0,0),(700066,'ml_reader_66',0,0),(700067,'ml_all-round_67',0,0),(700068,'ml_speed_68',0,0),(700069,'ml_precision_69',0,0),(700070,'ml_reader_70',0,0),(700071,'ml_all-round_71',0,0),(700072,'ml_speed_72',0,0),(700073,'ml_precision_73',0,0),(700074,'ml_reader_74',0,0),(700075,'ml_all-round_75',0,0),(700076,'ml_speed_76',0,0),(700077,'ml_precision_77',0,0),(700078,'ml_reader_78',0,0),(700079,'ml_all-round_79',0,0),(700080,'ml_speed_80',0,0),(700081,'ml_precision_81',0,0),(700082,'ml_reader_82',0,0),(700083,'ml_all-round_83',0,0),(700084,'ml_speed_84',0,0),(700085,'ml_precision_85',0,0),(700086,'ml_reader_86',0,0),(700087,'ml_all-round_87',0,0),(700088,'ml_speed_88',0,0),(700089,'ml_precision_89',0,0),(700090,'ml_reader_90',0,0),(700091,'ml_all-round_91',0,0),(700092,'ml_speed_92',0,0),(700093,'ml_precision_93',0,0),(700094,'ml_reader_94',0,0),(700095,'ml_all-round_95',0,0),(700096,'ml_speed_96',0,0),(700097,'ml_precision_97',0,0),(700098,'ml_reader_98',0,0),(700099,'ml_all-round_99',0,0),(700100,'ml_speed_100',0,0),(700101,'ml_precision_101',0,0),(700102,'ml_reader_102',0,0),(700103,'ml_all-round_103',0,0),(700104,'ml_speed_104',0,0),(700105,'ml_precision_105',0,0),(700106,'ml_reader_106',0,0),(700107,'ml_all-round_107',0,0),(700108,'ml_speed_108',0,0),(700109,'ml_precision_109',0,0),(700110,'ml_reader_110',0,0),(700111,'ml_all-round_111',0,0),(700112,'ml_speed_112',0,0),(700113,'ml_precision_113',0,0),(700114,'ml_reader_114',0,0),(700115,'ml_all-round_115',0,0),(700116,'ml_speed_116',0,0),(700117,'ml_precision_117',0,0),(700118,'ml_reader_118',0,0),(700119,'ml_all-round_119',0,0);
/*!40000 ALTER TABLE `sample_users` ENABLE KEYS */;
UNLOCK TABLES;
# trailing hash comment
