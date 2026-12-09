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
INSERT INTO `sample_users` VALUES (2,'fixture_alpha',0,0),(3,'fixture_beta',0,0),(4,'fixture_gamma',0,0),(5,'fixture_delta',0,0),(6,'fixture_eps',0,0),(7,'fixture_zeta',0,0);
/*!40000 ALTER TABLE `sample_users` ENABLE KEYS */;
UNLOCK TABLES;
# trailing hash comment
