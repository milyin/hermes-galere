# Galère

[English](README.md) · **Français** · [Русский](README.ru.md)

**Une équipe de développement logiciel autonome pour [Hermes Agent](https://github.com/NousResearch/hermes-agent).**

Vous fixez les objectifs du projet. Galère planifie le travail, répartit les tâches et veille à ce que chaque modification fasse l’objet d’une revue indépendante. Vous décidez quelles modifications intégrer.

> Galère est en cours de conception. Il n’y a pas encore de plugin à installer.

## Du ticket à la pull request

Vous ouvrez un ticket sur GitHub et lui ajoutez l’étiquette de votre installation de Galère.

> Si je me trompe en saisissant le nom du modèle pendant l’installation, j’aimerais pouvoir le corriger sans perdre mes réponses précédentes.

1. **Le gestionnaire GitHub** crée une fiche liée au ticket. Galère lance le processus prévu pour le projet dès que les conditions de démarrage sont réunies.
2. **Le développeur** reproduit le problème, corrige le programme d’installation et ouvre une pull request avec les résultats des tests.
3. **Le relecteur** teste la révision proposée. Il saisit un nom incorrect, le corrige et vérifie que les réponses précédentes ont bien été conservées. Si le test échoue, la fiche revient au développeur.
4. Vous approuvez la modification. **Le gestionnaire GitHub** enregistre votre accord et **l’agent de fusion** intègre le correctif dès que les dépendances le permettent.

Si une exécution se bloque, **le technicien** tente de la relancer et peut faire appel au **service de réparation**. Les décisions qui vous reviennent apparaissent dans l’interface web d’Hermes.

## Galère dans Hermes

Galère reprend la démarche de [Hermes Kanban Workflow](https://github.com/milyin/hermes-kanban-workflow). Elle gérera ses propres fiches sans dépendre d’Hermes Kanban. Chaque fiche indique à qui la tâche est confiée, de quelles autres tâches elle dépend et où elle en est. Les exigences, les échanges techniques et les conclusions des revues restent dans les tickets, les pull requests et les documents liés.

Des profils Hermes administrent le processus. La première version est prévue pour Linux et macOS. Les agents chargés du travail sur le projet utiliseront directement Codex. Le [document de conception](DESIGN.md) (en anglais) explique comment Galère se reconnectera à ces agents après un redémarrage de la passerelle Hermes.

Nous prévoyons d’utiliser le système d’installation de plugins d’Hermes et de proposer Galère au [catalogue de plugins de Nous Research](https://github.com/NousResearch/hermes-agent/tree/main/plugin-catalog).

## Pourquoi « Galère » ?

Une galère, c’est un navire à rames. Et quand il faut recommencer toute une installation pour une faute de frappe, on s’exclame volontiers « Quelle galère ! ». Chez les développeurs russophones, « галера » est un surnom ironique donné aux sociétés de sous-traitance informatique.

*Laissez Galère gérer.*
